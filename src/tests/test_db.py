from datetime import date

import pytest

from agrifact.build_db import ROOT, build, permit_key, to_date
from agrifact.status import allowed


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    return build(ROOT / "data/raw/2026-12-01", tmp_path_factory.mktemp("db") / "t.sqlite")


def pid(con, permit):
    return con.execute("SELECT id FROM product WHERE permit_key = ?", (permit_key(permit),)).fetchone()[0]


def test_counts_match_source(con):
    counts = dict(con.execute("SELECT list_status, COUNT(*) FROM product GROUP BY 1"))
    assert counts == {"listed": 2963, "removed": 2487}


def test_sale_ends_before_use(con):
    p = pid(con, "R-85/2021 h.r.")  # sale until 2026-05-15, use until 2027-05-15
    assert allowed(con, p, "sale", date(2026, 12, 1)) is False
    assert allowed(con, p, "use", date(2026, 12, 1)) is True


def test_end_date_is_inclusive(con):
    p = pid(con, "R-85/2021 h.r.")
    assert allowed(con, p, "sale", date(2026, 5, 15)) is True
    assert allowed(con, p, "sale", date(2026, 5, 16)) is False


def test_future_is_unknown(con):
    assert allowed(con, pid(con, "R-85/2021 h.r."), "use", date(2026, 12, 2)) is None


def test_removed_product(con):
    p = pid(con, "R-137/2019")  # Keeper AL; the source gives only the end of use
    assert allowed(con, p, "use", date(2026, 12, 1)) is False
    assert allowed(con, p, "sale", date(2026, 12, 1)) is False  # sale never outlasts use


def test_source_errors_are_flagged(con):
    codes = con.execute("SELECT code FROM data_issue WHERE product_id = ?", (pid(con, "R-52/2023"),))
    assert ("date_order",) in codes.fetchall()


def test_ordinals_are_not_dates():
    assert to_date(2013.0) is None
    assert to_date("") is None
