"""Draw status questions from the register into data/pl-ppp-validity-status-questions.csv.

Usage: python -m agrifact.status_questions

The draw depends only on the register and SEED, so it can be repeated exactly.
"""
import csv
import random
import re
import sqlite3
from collections import Counter
from datetime import date

from agrifact import REGISTER_DB, STATUS_QUESTIONS
from agrifact.status import allowed
from agrifact.templates import SALE, USE

SEED = 2026
PER_GROUP = 50
# Group name by (sale allowed, use allowed)
GROUPS = {(True, True): "sale_and_use", (False, True): "use_only", (False, False): "none"}
# Parallel trade (h.r., i.r.), minor use (PE) and one-off (R/j) permits, see the legend in the source file.
SPECIAL = re.compile(r"[hi]\.r\.?$|/?pe$|^r/j")


def name_key(name):
    return " ".join(name.lower().split())


def eligible(con):
    """Group name -> products with a unique name, an ordinary permit and both labels known."""
    today = date.fromisoformat(con.execute("SELECT MAX(snapshot_date) FROM source_file").fetchone()[0])
    flagged = {row[0] for row in con.execute("SELECT product_id FROM data_issue")}
    products = con.execute("SELECT id, name, permit_no, permit_key FROM product ORDER BY id").fetchall()
    names = Counter(name_key(p[1]) for p in products)
    groups = {group: [] for group in GROUPS.values()}
    for pid, name, permit_no, key in products:
        if pid in flagged or names[name_key(name)] > 1 or SPECIAL.search(key):
            continue
        group = GROUPS.get((allowed(con, pid, "sale", today), allowed(con, pid, "use", today)))
        if group:
            groups[group].append((pid, name, permit_no))
    return groups


def draw(con):
    rng = random.Random(SEED)
    for group, products in eligible(con).items():
        for i, (pid, name, permit_no) in enumerate(rng.sample(products, PER_GROUP)):
            ends = dict(con.execute("SELECT action, valid_to FROM validity WHERE product_id = ?", (pid,)))
            sale_ok, use_ok = next(k for k, v in GROUPS.items() if v == group)
            for action, templates, ok in (("sale", SALE, sale_ok), ("use", USE, use_ok)):
                n = i % len(templates)
                yield {
                    "product": name, "permit_no": permit_no, "status_group": group, "action": action,
                    "template": n + 1, "question": templates[n].format(name=name),
                    "answer": "yes" if ok else "no",
                    "last_sale": ends.get("sale", ""), "last_use": ends.get("use", ""),
                }


if __name__ == "__main__":
    con = sqlite3.connect(REGISTER_DB)
    rows = [{"id": f"S{i:03}", **row} for i, row in enumerate(draw(con), start=1)]
    with open(STATUS_QUESTIONS, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print({group: len(products) for group, products in eligible(con).items()}, len(rows), "questions")
