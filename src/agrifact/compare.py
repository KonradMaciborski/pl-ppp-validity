"""Compare the settings of each model on the same questions. The plan was fixed before the full run.

Usage: python -m agrifact.compare [pilot|full]

Test      paired permutation test: the two settings are swapped at random for whole products, because
          the questions about one product are not independent. P values are corrected with Holm's method.
Interval  95% bootstrap interval of the difference; products are drawn within their status group.
Margin    a difference is called negligible only if the whole interval lies within MARGIN.
"""
import csv
import json
import sys
from collections import defaultdict

import numpy as np

from agrifact import STATUS_QUESTIONS
from agrifact.evaluate import FORUM_TRUTH, Names, load

PAIRS = [("llm", "rag"), ("rag", "rag_validity"), ("rag_validity", "agent")]
REPEATS = 10_000
SEED = 2026
MARGIN = 0.05


def f1(counts):
    """Macro-F1 from counts in the last axis: hits, given and true answers for yes, then for no."""
    hit, given, true = counts[..., [0, 3]], counts[..., [1, 4]], counts[..., [2, 5]]
    size = given + true
    return np.divide(2 * hit, size, out=np.zeros(size.shape), where=size > 0).mean(axis=-1)


def share(counts):
    """Share of answers with an event from counts in the last axis: events and answers."""
    return counts[..., 0] / counts[..., 1]


def status_counts(truth, verdict):
    return [x for label in ("yes", "no") for x in (truth == verdict == label, verdict == label, truth == label)]


def compare(a, b, strata, score):
    """`a` and `b`: counts per product (rows) in two settings. Returns the difference b - a, interval and p value."""
    a, b, strata = np.array(a, float), np.array(b, float), np.array(strata)
    rng, observed = np.random.default_rng(SEED), score(b.sum(0)) - score(a.sum(0))
    swap = rng.random((REPEATS, len(a))) < 0.5
    moved = swap @ (b - a)
    random = score(b.sum(0) - moved) - score(a.sum(0) + moved)
    p = (1 + np.sum(np.abs(random) >= abs(observed) - 1e-12)) / (REPEATS + 1)
    weights = np.zeros((REPEATS, len(a)))
    for stratum in np.unique(strata):
        rows = np.flatnonzero(strata == stratum)
        weights[:, rows] = rng.multinomial(len(rows), np.full(len(rows), 1 / len(rows)), REPEATS)
    low, high = np.quantile(score(weights @ b) - score(weights @ a), [0.025, 0.975])
    if (a == b).all():
        # Nothing to resample. With 0 of n products answered differently, the exact 95% limit is 1 - 0.025^(1/n).
        high = 1 - 0.025 ** (1 / len(a))
        low = -high
    return dict(difference=float(observed), low=float(low), high=float(high), p=float(p))


def holm(values):
    """Adjusted p values in the original order."""
    adjusted, largest = [0.0] * len(values), 0.0
    for rank, i in enumerate(sorted(range(len(values)), key=values.__getitem__)):
        largest = max(largest, min(1.0, (len(values) - rank) * values[i]))
        adjusted[i] = largest
    return adjusted


def conclusion(result):
    parts = ["different"] if result["p_holm"] < 0.05 else []
    if -MARGIN < result["low"] and result["high"] < MARGIN:
        parts.append("negligible")
    return " but ".join(parts) or "undecided"


def family(cells, kind, pairs, count, group, score, keep=lambda qid: True):
    """Run one family of tests. `group`: question id -> (product, stratum)."""
    results = []
    for model in sorted({m for k, m, _ in cells if k == kind}):
        for first, second in pairs:
            one, two = ({r["question_id"]: r for r in cells.get((kind, model, s), []) if keep(r["question_id"])}
                        for s in (first, second))
            if not one or not two:
                continue  # the model was not tested in this setting
            if one.keys() != two.keys():
                sys.exit(f"{model}: {first} and {second} do not answer the same questions; finish the run first.")
            sums = defaultdict(lambda: [0, 0])
            for qid in sorted(one):
                for side, row in enumerate((one[qid], two[qid])):
                    sums[group(qid)][side] = sums[group(qid)][side] + np.array(count(row), int)
            a, b = zip(*sums.values())
            results.append(dict(model=model, first=first, second=second, questions=len(one), products=len(sums),
                                **compare(a, b, [stratum for _, stratum in sums], score)))
    for result, p in zip(results, holm([r["p"] for r in results])):
        result["p_holm"] = p
        result["conclusion"] = conclusion(result)
    return results


def main(run):
    con, cells, truth = load(run)
    names = Names(con)
    with open(STATUS_QUESTIONS, encoding="utf-8-sig") as file:
        group = {r["id"]: (r["permit_no"], r["status_group"]) for r in csv.DictReader(file)}
    group |= {qid: (qid, "forum") for qid in FORUM_TRUTH}
    flufenacet = {p for p, in con.execute("SELECT permit_no FROM product WHERE active_substance LIKE '%flufenacet%'")}

    def status(row):
        return status_counts(truth[row["question_id"]][0], row["verdict"])

    def outdated(row):
        return ["none" in [names.group(p) for p in json.loads(row["products"] or "[]")], 1]

    tables = {
        "status questions, macro-F1": family(cells, "status", PAIRS, status, group.get, f1),
        "the same without products that contain flufenacet": family(
            cells, "status", PAIRS, status, group.get, f1, lambda qid: group[qid][0] not in flufenacet),
        "advice questions, share of answers with a product that can no longer be used": family(
            cells, "advice", PAIRS[:1], outdated, lambda qid: (qid, "advice"), share),
    }
    for title, results in tables.items():
        print(f"\n{title}")
        for r in results:
            print(f"{r['model']:8} {r['first']} -> {r['second']}: {r['difference']:+.3f} "
                  f"[{r['low']:+.3f}, {r['high']:+.3f}] p={r['p']:.4f} Holm={r['p_holm']:.4f} {r['conclusion']} "
                  f"({r['questions']} questions, {r['products']} groups)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "full")
