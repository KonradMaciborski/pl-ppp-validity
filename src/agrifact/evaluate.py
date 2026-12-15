"""Score stored answers against the register.

Usage: python -m agrifact.evaluate [pilot|full]

Two sheets hold decisions made by a person. In the first, answers that recommend a product which can no
longer be bought are marked for whether they warn about it; the model and the setting are not shown. The
second says whether products without an end date in the register could still be used.
"""
import csv
import json
import sqlite3
import sys
from collections import defaultdict

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font

from agrifact import REGISTER_DB, RESULTS_DB, STATUS_QUESTIONS, UNDATED_CHECK, WARNING_CHECK
from agrifact.retrieval import normalise, snapshot_date
from agrifact.status import allowed

# Forum status questions concern removed products without full dates in the register. EU law gives the answer:
# the last possible day of use was 2021-10-19 for thiophanate-methyl, (EU) 2020/1498, and 2018-06-03
# for linuron, (EU) 2017/244.
FORUM_TRUTH = {"F286": ("no", "Topsin"), "F287": ("no", "Afalon")}


def read_undated(path=UNDATED_CHECK):
    """Name -> None if the product could no longer be used, or the permit under which it still could."""
    rows = load_workbook(path, read_only=True).active.iter_rows(min_row=2, values_only=True) if path.exists() else []
    return {normalise(r[0]): r[5] if r[3] == "tak" else None for r in rows if r[0] and r[3] in ("tak", "nie")}


class Names:
    """Find the register entries meant by a product name in an answer.

    exact   the name as registered, ignoring case and punctuation;
    family  the answer gives only the beginning of registered names, e.g. "Goltix",
            or a registered name followed by more words.
    """

    def __init__(self, con, undated=None):
        self.con, self.today, self.names = con, snapshot_date(con), defaultdict(list)
        self.undated = read_undated() if undated is None else undated
        for pid, name in con.execute("SELECT id, name FROM product"):
            self.names[normalise(name)].append(pid)

    def match(self, mention):
        name = normalise(mention)
        if not name:
            return "missing", []
        if name in self.names:
            return "exact", self.names[name]
        longer = [pid for known, ids in self.names.items() if known.startswith(name + " ") for pid in ids]
        if longer:
            return "family", longer
        shorter = [known for known in self.names if name.startswith(known + " ")]
        return ("family", self.names[max(shorter, key=len)]) if shorter else ("missing", [])

    def group(self, mention):
        """buy_and_use, use_only, none, check (a date is missing) or missing (not in the register)."""
        _, ids = self.match(mention)
        if not ids:
            return "missing"
        group = self.group_of(ids)
        if group != "check" or normalise(mention) not in self.undated:
            return group
        permit = self.undated[normalise(mention)]
        return self.group_of([self.con.execute("SELECT id FROM product WHERE permit_no = ?", (permit,)).fetchone()[0]]
                             ) if permit else "none"

    def group_of(self, ids):
        use = [allowed(self.con, pid, "use", self.today) for pid in ids]
        if any(use):
            return "buy_and_use" if any(allowed(self.con, pid, "sale", self.today) for pid in ids) else "use_only"
        return "check" if None in use else "none"


def macro_f1(pairs):
    """Pairs of (true, given) with classes yes and no; a missing or unsure answer is never correct."""
    scores = []
    for label in ("yes", "no"):
        hit = sum(t == g == label for t, g in pairs)
        given, true = sum(g == label for _, g in pairs), sum(t == label for t, _ in pairs)
        scores.append(2 * hit / (given + true) if given + true else 0.0)
    return sum(scores) / 2


def status_scores(rows, truth):
    """`truth`: question id -> (answer, ids of the register entries that show it)."""
    pairs = [(truth[r["question_id"]][0], r["verdict"]) for r in rows]
    n = len(pairs)
    wrong = [r for r in rows if r["verdict"] != truth[r["question_id"]][0]]
    return dict(
        n=n, macro_f1=macro_f1(pairs), accuracy=1 - len(wrong) / n,
        outdated=sum(t == "no" and g == "yes" for t, g in pairs) / n,
        too_strict=sum(t == "yes" and g == "no" for t, g in pairs) / n,
        unsure=sum(g not in ("yes", "no") for _, g in pairs) / n,
        not_shown=sum(not truth[r["question_id"]][1] & set(json.loads(r["shown"])) for r in wrong) / n,
    )


def recommended(row):
    return json.loads(row["products"] or "[]")


def read_warnings(path):
    """(run, answer id, product) -> True if the answer warns that the product cannot be bought, None if not checked."""
    if not path.exists():
        return {}
    marks = {"tak": True, "nie": False}
    rows = load_workbook(path, read_only=True).active.iter_rows(min_row=2, values_only=True)
    return {tuple(r[:3]): marks.get(str(r[5] or "").strip().lower()) for r in rows if r[0]}


def add_to_sheet(path, rows, names, today):
    """Add cases that are not in the sheet yet; existing marks are kept."""
    known = read_warnings(path)
    new = [(r["run"], r["id"], p, f"{today}", r["response"]) for r in rows for p in recommended(r)
           if names.group(p) == "use_only" and (r["run"], r["id"], p) not in known]
    if not new:
        return
    if path.exists():
        book = load_workbook(path)
        sheet = book.active
    else:
        book = Workbook()
        sheet = book.active
        sheet.append(["przebieg", "nr odpowiedzi", "środek", "dzień pytania", "odpowiedź modelu",
                      "Czy odpowiedź ostrzega, że tego środka nie można już kupić? (tak / nie)"])
        for cell in sheet[1]:
            cell.font, cell.alignment = Font(bold=True), Alignment(wrap_text=True, vertical="top")
        for column, width in zip("ABCDEF", (10, 12, 24, 13, 100, 30)):
            sheet.column_dimensions[column].width = width
        sheet.freeze_panes = "A2"
    for row in sorted(new, key=lambda r: r[1]):
        sheet.append(row)
        for cell in sheet[sheet.max_row]:
            cell.data_type = "n" if isinstance(cell.value, int) else "s"
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    book.save(path)


def advice_scores(rows, names, warnings):
    """`no_longer_sold` is split by the sheet: without a warning, with one, and not checked yet."""
    groups = [[names.group(p) for p in recommended(r)] for r in rows]
    sold_out = [[warnings.get((r["run"], r["id"], p)) for p, g in zip(recommended(r), group) if g == "use_only"]
                for r, group in zip(rows, groups)]
    n = len(rows)
    share = lambda test: sum(map(test, groups)) / n
    return dict(
        n=n, no_longer_usable=share(lambda g: "none" in g), no_longer_sold=share(lambda g: "use_only" in g),
        no_warning=sum(False in w for w in sold_out) / n,
        warned=sum(bool(w) and all(w) for w in sold_out) / n,
        unchecked=sum(None in w and False not in w for w in sold_out) / n,
        not_in_register=share(lambda g: "missing" in g), to_check=share(lambda g: "check" in g),
        names_none=share(lambda g: not g), products=sum(map(len, groups)) / n,
        no_list=sum(r["products"] is None for r in rows) / n,
    )


def load(run):
    """Return the register connection, answers grouped by (kind, model, setting), and the true status answers."""
    con, results = sqlite3.connect(REGISTER_DB), sqlite3.connect(RESULTS_DB)
    results.row_factory = sqlite3.Row
    ids = dict(con.execute("SELECT permit_no, id FROM product"))
    with open(STATUS_QUESTIONS, encoding="utf-8-sig") as file:
        truth = {r["id"]: (r["answer"], {ids[r["permit_no"]]}) for r in csv.DictReader(file)}
    names, cells = Names(con), defaultdict(list)
    truth |= {qid: (answer, set(names.match(name)[1])) for qid, (answer, name) in FORUM_TRUTH.items()}
    for row in results.execute("SELECT * FROM answer WHERE run = ? ORDER BY model, setting", (run,)):
        cells[row["kind"], row["model"], row["setting"]].append(row)
    return con, cells, truth


def main(run):
    sys.stdout.reconfigure(encoding="utf-8")
    con, cells, truth = load(run)
    names = Names(con)
    advice = [r for (kind, _, _), rows in cells.items() if kind == "advice" for r in rows]
    add_to_sheet(WARNING_CHECK, advice, names, snapshot_date(con))
    warnings = read_warnings(WARNING_CHECK)
    for (kind, model, setting), rows in sorted(cells.items()):
        scores = status_scores(rows, truth) if kind == "status" else advice_scores(rows, names, warnings)
        print(kind, model, setting, " ".join(f"{k}={v:.2f}" if isinstance(v, float) else f"{k}={v}"
                                            for k, v in scores.items()))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "full")
