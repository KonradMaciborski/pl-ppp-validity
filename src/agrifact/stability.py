"""How often a model gives the same result when the same question is asked three times.

Usage: python -m agrifact.stability     after the runs full, repeat1, and repeat2

The result is the final word for status questions and, for advice questions, whether the answer
recommends a product that can no longer be used. Names that occur only in the repeated answers and have
no end date were not decided by hand; they count as no longer usable, because every product without a
date was removed by January 2019 (agrifact.removals).
"""
import json
import sqlite3
import sys
from collections import defaultdict

from agrifact import REGISTER_DB, RESULTS_DB
from agrifact.evaluate import Names

RUNS = ("full", "repeat1", "repeat2")


def stability(results, names):
    """(kind, model, setting) -> (questions with the same result in all runs, questions)."""
    given = defaultdict(list)
    for run in RUNS:
        for model, setting, qid, kind, verdict, products in results.execute(
                "SELECT model, setting, question_id, kind, verdict, products FROM answer WHERE run = ?", (run,)):
            outcome = verdict if kind == "status" else bool(
                {"none", "check"} & set(map(names.group, json.loads(products or "[]"))))
            given[kind, model, setting, qid].append(outcome)
    same = defaultdict(lambda: [0, 0])
    for (*cell, _), outcomes in given.items():
        if len(outcomes) == len(RUNS):
            same[tuple(cell)][0] += len(set(outcomes)) == 1
            same[tuple(cell)][1] += 1
    return dict(same)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    cells = stability(sqlite3.connect(RESULTS_DB), Names(sqlite3.connect(REGISTER_DB)))
    for cell, (same, n) in sorted(cells.items()):
        print(*cell, f"{same}/{n}")


if __name__ == "__main__":
    main()
