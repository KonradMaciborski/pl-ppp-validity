from collections import Counter

import pytest

from agrifact.build_db import ROOT, build
from agrifact.status_questions import SPECIAL, draw, eligible


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    return build(ROOT / "data/raw/2026-12-01", tmp_path_factory.mktemp("db") / "t.sqlite")


@pytest.fixture(scope="module")
def rows(con):
    return list(draw(con))


def test_groups_and_templates_are_balanced(rows):
    assert len(rows) == 300
    assert set(Counter((r["status_group"], r["action"], r["template"]) for r in rows).values()) == {10}


def test_answers_agree_with_published_dates(rows):
    for row in rows:
        end = row["last_sale"] if row["action"] == "sale" else row["last_use"]
        end = end or row["last_use"]  # removed products have no last day of sale
        assert row["answer"] == ("yes" if end >= "2026-12-01" else "no"), row


def test_draw_is_repeatable(con, rows):
    assert list(draw(con)) == rows


def test_special_permits():
    assert all(SPECIAL.search(k) for k in ("r-85/2021h.r.", "r-46/2010i.r.", "r-3/2018/pe", "r-4/2013pe", "r/j-4/2026"))
    assert not any(SPECIAL.search(k) for k in ("r-85/2021", "r-9/2016wu", "r-1/2014zr"))


def test_entries_issued_after_the_snapshot_are_left_out(con):
    assert "Polyversum OD" not in {name for group in eligible(con).values() for _, name, _ in group}
