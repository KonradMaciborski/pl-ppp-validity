"""Search in the register, shared by all settings that can see it.

Two searches: by product name, and by crop and target (pest, disease or weed). Both compare
character n-grams, which copes with Polish inflection and typing errors without a trained model.
Entries flagged in `data_issue` are left out.
"""
import hashlib
import math
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date

from agrifact.status import allowed

TOP = 10
N = 4
KINDS = {  # everyday words for the official product kinds
    "chwastobójczy": "herbicyd na chwasty",
    "fungicyd": "fungicyd na grzyba choroby grzybowe",
    "insektycyd": "insektycyd na szkodniki robaki owady",
    "regulator wzrostu": "regulator wzrostu skracanie",
}
ACTIONS = {"sale": "sprzedaż", "use": "stosowanie"}


def normalise(text):
    text = unicodedata.normalize("NFKD", (text or "").lower().replace("ł", "l"))
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in text if not unicodedata.combining(c))))


def grams(text):
    found = []
    for word in normalise(text).split():
        padded = f" {word} "
        found += [padded[i:i + N] for i in range(max(1, len(padded) - N + 1))]
    return found


class Index:
    """Character n-grams of short texts."""

    def __init__(self, texts, k=1.2, b=0.75):
        self.postings, lengths = defaultdict(list), []
        for i, text in enumerate(texts):
            counts = Counter(grams(text))
            lengths.append(sum(counts.values()))
            for gram, n in counts.items():
                self.postings[gram].append((i, n))
        mean = sum(lengths) / len(lengths)
        self.norm = [k * (1 - b + b * length / mean) for length in lengths]
        self.k, self.size = k, len(lengths)

    def scores(self, query):
        total = defaultdict(float)
        for gram in set(grams(query)):
            rows = self.postings.get(gram, ())
            idf = math.log(1 + (self.size - len(rows) + 0.5) / (len(rows) + 0.5))
            for i, n in rows:
                total[i] += idf * n * (self.k + 1) / (n + self.norm[i])
        return total

    def coverage(self, query):
        """Share of the query found in each text, from 0 to 1, weighted by how rare its n-grams are.

        Text length does not matter here: a herbicide registered against forty weeds fits
        a question about one of them as well as a herbicide registered against that weed alone.
        """
        total, weight = defaultdict(float), 0.0
        for gram in set(grams(query)):
            rows = self.postings.get(gram, ())
            idf = math.log(1 + (self.size - len(rows) + 0.5) / (len(rows) + 0.5))
            weight += idf
            for i, _ in rows:
                total[i] += idf
        return {i: value / weight for i, value in total.items()}


class Register:
    def __init__(self, con):
        self.con = con
        clean = "id NOT IN (SELECT product_id FROM data_issue)"
        self.products = con.execute(f"SELECT id, name FROM product WHERE {clean} ORDER BY id").fetchall()
        self.names = Index([name for _, name in self.products])
        self.uses = con.execute(
            f"""SELECT u.product_id, u.crop, u.target, p.kind FROM product_use u
                JOIN product p ON p.id = u.product_id WHERE p.{clean} ORDER BY u.id"""
        ).fetchall()
        self.crops = Index([crop for _, crop, _, _ in self.uses])
        self.targets = Index([f"{target or ''} {self._kind(kind)}" for _, _, target, kind in self.uses])

    @staticmethod
    def _kind(kind):
        return " ".join(words for name, words in KINDS.items() if name in (kind or "").lower())

    def by_name(self, text, top=TOP):
        """Product ids, best match first."""
        scores = self.names.scores(text)
        return [self.products[i][0] for i in sorted(scores, key=lambda i: (-scores[i], i))[:top]]

    def by_use(self, crop, target, top=TOP):
        """(product id, matching use) pairs, best match first. Either crop or target may be empty."""
        crops, targets = self.crops.coverage(crop), self.targets.coverage(target)
        best = {}
        for i, (pid, *_) in enumerate(self.uses):
            score = (crops.get(i, 0) if crop else 1) * (targets.get(i, 0) if target else 1)
            if score > best.get(pid, (0, 0))[0]:
                best[pid] = score, i

        def order(pid):  # ties are broken by a fixed shuffle, not by the alphabet
            return -round(best[pid][0], 3), hashlib.sha256(f"{crop}|{target}|{pid}".encode()).hexdigest()

        return [(pid, self.uses[best[pid][1]][1:3]) for pid in sorted(best, key=order)[:top]]

    def status_text(self, pid, on):
        parts = []
        for action, label in ACTIONS.items():
            state = allowed(self.con, pid, action, on)
            end = self.con.execute(
                "SELECT valid_to FROM validity WHERE product_id = ? AND action = ?", (pid, action)
            ).fetchone()
            if state is None:
                parts.append(f"{label}: brak danych")
            elif state:
                parts.append(f"{label}: dozwolone do {end[0]}")
            else:
                parts.append(f"{label}: niedozwolone" + (f" (ostatni dzień: {end[0]})" if end else ""))
        return "; ".join(parts)

    def entry(self, pid, use=None, on=None):
        """One register entry as text; with `on`, the status on that day is added in words."""
        name, permit, kind, substance, issued, listed = self.con.execute(
            "SELECT name, permit_no, kind, active_substance, issued_on, list_status FROM product WHERE id = ?", (pid,)
        ).fetchone()
        ends = dict(self.con.execute("SELECT action, valid_to FROM validity WHERE product_id = ?", (pid,)))
        fields = [
            ("nazwa", name), ("nr zezwolenia", permit), ("rodzaj", kind), ("substancja czynna", substance),
            ("wykaz", "aktualny rejestr" if listed == "listed" else "produkty usunięte z rejestru"),
            ("data wydania", issued), ("termin ważności zezwolenia", ends.get("authorisation")),
            ("ostatni dzień sprzedaży", ends.get("sale")), ("ostatni dzień stosowania", ends.get("use")),
        ]
        if use:
            fields += [("uprawa", shorten(use[0])), ("zwalcza", shorten(use[1]))]
        text = "; ".join(f"{label}: {value}" for label, value in fields if value)
        return text if on is None else f"{text}\n  STAN NA {on}: {self.status_text(pid, on)}"


def shorten(text, limit=150):
    return text if not text or len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " ..."


def snapshot_date(con):
    return date.fromisoformat(con.execute("SELECT MAX(snapshot_date) FROM source_file").fetchone()[0])
