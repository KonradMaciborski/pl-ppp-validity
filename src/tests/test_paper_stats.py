import sqlite3

import pytest

from agrifact.paper_stats import kappa


def test_kappa_matches_a_worked_example():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE review (grower_1 TEXT, grower_2 TEXT)")
    votes = [("include", "include")] * 20 + [("include", "exclude")] * 5 + [("exclude", "include")] * 10
    con.executemany("INSERT INTO review VALUES (?, ?)", votes + [("exclude", "exclude")] * 15)
    assert kappa(con) == pytest.approx(0.4)
