import pytest

from agrifact.paper_results import PARTS, figure, part


def test_each_answer_belongs_to_one_part():
    assert part([]) == "nothing"
    assert part(["buy_and_use", "use_only"]) == "allowed"
    assert part(["buy_and_use", "missing"]) == "unknown"
    assert part(["missing", "none"]) == "outdated"  # the worst case counts
    with pytest.raises(ValueError):
        part(["check"])


def test_bars_have_the_right_length():
    text = figure(lambda model, setting: {key: 25 for key, *_ in PARTS}, width=8)
    assert "(6.000," in text and "(7.970," in text  # the last quarter, with a small gap
