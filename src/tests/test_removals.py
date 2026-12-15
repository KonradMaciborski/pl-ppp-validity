from agrifact.removals import removals


def test_products_without_a_date_were_removed_long_ago():
    rows = list(removals())
    assert ("Cruiser 70 WS", "R-66/2011", (2018, 12), None) in rows
    assert max(removed for _, _, removed, last in rows if last is None) == (2019, 1)
