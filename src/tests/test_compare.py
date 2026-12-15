import numpy as np
import pytest

from agrifact.compare import compare, conclusion, f1, family, holm, share, status_counts
from agrifact.evaluate import macro_f1


def test_f1_from_counts_agrees_with_evaluate():
    pairs = [("yes", "yes"), ("yes", "no"), ("no", "no"), ("no", "unknown"), ("no", None), ("yes", "yes")]
    assert f1(np.array([status_counts(*p) for p in pairs], float).sum(0)) == pytest.approx(macro_f1(pairs))


def test_holm():
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert holm([0.5, 0.9]) == [1.0, 1.0]


def test_clear_difference_is_found():
    result = compare([[1, 1]] * 30 + [[0, 1]] * 70, [[0, 1]] * 100, ["x"] * 100, share)
    assert result["difference"] == pytest.approx(-0.3) and result["p"] < 0.001
    assert result["low"] < -0.3 < result["high"] < 0


def test_exact_p_value_of_a_small_example():
    """Five products, all better in the second setting: 2 of 32 swaps are as extreme."""
    result = compare([[1, 1]] * 5, [[0, 1]] * 5, ["x"] * 5, share)
    assert result["p"] == pytest.approx(2 / 32, abs=0.01)


def test_identical_answers_still_have_an_interval():
    result = compare([[0, 1]] * 150, [[0, 1]] * 150, ["x"] * 150, share)
    assert result["p"] == 1 and result["high"] == pytest.approx(0.0243, abs=1e-4)
    assert conclusion({**result, "p_holm": 1.0}) == "negligible"
    few = compare([[0, 1]] * 12, [[0, 1]] * 12, ["x"] * 12, share)
    assert conclusion({**few, "p_holm": 1.0}) == "undecided"


def test_questions_about_one_product_form_one_group():
    def rows(events):
        return [{"question_id": f"Q{n}", "event": e} for n, e in enumerate(events)]

    cells = {("status", "m", "llm"): rows([1, 1, 0, 0]), ("status", "m", "rag"): rows([0, 0, 0, 0])}
    result, = family(cells, "status", [("llm", "rag"), ("rag", "agent")], lambda r: [r["event"], 1],
                     lambda qid: (int(qid[1]) // 2, "x"), share)
    assert (result["questions"], result["products"]) == (4, 2)
    assert result["p"] == 1  # only one product differs, so swapping it changes nothing but the sign


def test_incomplete_run_is_refused():
    cells = {("status", "m", "llm"): [{"question_id": "Q1"}], ("status", "m", "rag"): [{"question_id": "Q2"}]}
    with pytest.raises(SystemExit):
        family(cells, "status", [("llm", "rag")], lambda r: [0, 1], lambda q: (q, "x"), share)
