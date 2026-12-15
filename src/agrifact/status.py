"""Ground truth: what was allowed for a product on a given day."""
from datetime import date


def allowed(con, product_id, action, on):
    """True/False for 'sale' or 'use' on a day, or None when the register cannot tell.

    Days after the snapshot are unknown: permits are often extended or withdrawn later.
    Days before the issue date are False; without an issue date they are unknown.
    Sale never outlasts use, so a missing last day of sale is bounded by the last day of use.
    """
    if action not in ("sale", "use"):
        raise ValueError(action)
    issued, snapshot, end = con.execute(
        """SELECT p.issued_on, s.snapshot_date, v.valid_to
           FROM product p JOIN source_file s ON s.id = p.source_file_id
           LEFT JOIN validity v ON v.product_id = p.id AND v.action = ?
           WHERE p.id = ?""",
        (action, product_id),
    ).fetchone()
    snapshot = date.fromisoformat(snapshot)
    if on > snapshot:
        return None
    if issued and on < date.fromisoformat(issued):
        return False
    if end is None:
        if action == "sale" and allowed(con, product_id, "use", on) is False:
            return False
        return None
    if on > date.fromisoformat(end):
        return False
    if issued is None and on < snapshot:
        return None
    return True
