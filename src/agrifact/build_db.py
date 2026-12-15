"""Build the SQLite database from one snapshot of the Polish register.

Usage: python -m agrifact.build_db [SNAPSHOT_DIR] [DB_PATH]
"""
import hashlib
import re
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

import openpyxl
import xlrd

from agrifact import REGISTER_DB, ROOT

SCHEMA = Path(__file__).with_name("register.sql")
PERMIT = re.compile(r"^R\s*(-|/j)\s*-?\s*\d+\s*[a-z]?\s*/\s*\d{4}", re.IGNORECASE)
ACTIONS = ("authorisation", "sale", "use")


def permit_key(value):
    return re.sub(r"\s", "", str(value)).lower()


def clean(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", str(value).replace("_x000D_", " ")).strip() or None


def to_date(value, datemode=0):
    """Excel value -> date, or None when the cell holds no date."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, float) and value > 20000:  # smaller numbers are ordinals or years
        return xlrd.xldate_as_datetime(value, datemode).date()
    return None


def issue_dates(sheet, datemode):
    """Permit key -> issue date. Column order changes over the years, so search each row."""
    found = {}
    for i in range(sheet.nrows):
        row = sheet.row_values(i)
        permits = [v for v in row if isinstance(v, str) and PERMIT.match(v.strip())]
        dates = [d for d in (to_date(v, datemode) for v in row) if d]
        if len(permits) == 1 and len(dates) == 1:
            found.setdefault(permit_key(permits[0]), set()).add(dates[0])
    # A permit with conflicting dates is left without one.
    return {k: next(iter(v)) for k, v in found.items() if len(v) == 1}


def find_issues(issued_on, limits, snapshot):
    if issued_on and issued_on > snapshot:  # the source sometimes repeats the expiry date here
        yield "issued_after_snapshot", str(issued_on)
    if issued_on and any(d < issued_on for d in limits.values()):
        yield "ends_before_issue", None
    known = [limits[a] for a in ACTIONS if a in limits]
    if known != sorted(known):
        yield "date_order", " / ".join(map(str, known))


def build(snapshot, db_path):
    snapshot, db_path = Path(snapshot), Path(db_path)
    snapshot_date = date.fromisoformat(snapshot.name)  # the folder name is the snapshot date
    db_path.unlink(missing_ok=True)
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA.read_text(encoding="utf-8"))

    def add_source(name):
        path = snapshot / name
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        return path, con.execute(
            "INSERT INTO source_file (snapshot_date, path, sha256) VALUES (?, ?, ?)",
            (snapshot.name, name, digest),
        ).lastrowid

    def add_product(fields, limits):
        issued = fields["issued_on"]
        fields = {**fields, "issued_on": str(issued) if issued else None}
        pid = con.execute(
            f"INSERT INTO product ({', '.join(fields)}) VALUES ({', '.join('?' * len(fields))})",
            list(fields.values()),
        ).lastrowid
        con.executemany(
            "INSERT INTO validity VALUES (?, ?, ?)", [(pid, a, str(d)) for a, d in limits.items()]
        )
        con.executemany(
            "INSERT INTO data_issue VALUES (?, ?, ?)",
            [(pid, code, detail) for code, detail in find_issues(issued, limits, snapshot_date)],
        )

    register, register_id = add_source("rejestr_sor.xlsx")
    changes, changes_id = add_source("zmiany_rejestru.xls")
    book = xlrd.open_workbook(changes)
    issued = issue_dates(book.sheet_by_name("wydane zezwolenia"), book.datemode)

    sheet = openpyxl.load_workbook(register, read_only=True).worksheets[0]
    for n, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        if not row[1]:
            continue
        key = permit_key(row[1])
        limits = {a: to_date(v) for a, v in zip(ACTIONS, row[11:14])}
        add_product(
            dict(permit_no=clean(row[1]), permit_key=key, name=clean(row[2]), kind=clean(row[3]),
                 holder=clean(row[4]), producer=clean(row[5]), active_substance=clean(row[6]),
                 issued_on=issued.get(key), list_status="listed",
                 source_file_id=register_id, source_row=n),
            {a: d for a, d in limits.items() if d},
        )

    sheet = book.sheet_by_name("Produkty usunięte z rejestru")
    for i in range(2, sheet.nrows):
        row = sheet.row_values(i)
        if not (clean(row[1]) and clean(row[2])):
            continue  # month heading
        use_end = to_date(row[6], book.datemode)
        add_product(
            dict(permit_no=clean(row[2]), permit_key=permit_key(row[2]), name=clean(row[1]),
                 kind=clean(row[4]), holder=None, producer=clean(row[5]), active_substance=None,
                 issued_on=to_date(row[3], book.datemode), list_status="removed",
                 source_file_id=changes_id, source_row=i + 1),
            {"use": use_end} if use_end else {},
        )

    uses, uses_id = add_source("rejestr_zastosowanie.xlsx")
    listed = {}
    for pid, key, name in con.execute("SELECT id, permit_key, name FROM product WHERE list_status = 'listed'"):
        listed[key, name] = listed[key] = pid
    sheet = openpyxl.load_workbook(uses, read_only=True).worksheets[0]
    for i, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        if not row[1]:
            continue
        key = permit_key(row[1])
        con.execute(
            "INSERT INTO product_use (product_id, crop, target, source_file_id, source_row) VALUES (?, ?, ?, ?, ?)",
            (listed.get((key, clean(row[0]))) or listed[key], clean(row[7]), clean(row[8]), uses_id, i),
        )

    con.execute(
        """INSERT INTO data_issue
           SELECT id, 'repeated_permit', permit_no FROM product WHERE permit_key IN
           (SELECT permit_key FROM product GROUP BY permit_key HAVING COUNT(*) > 1)"""
    )
    con.commit()
    return con


if __name__ == "__main__":
    args = sys.argv[1:]
    snap = args[0] if args else max((ROOT / "data" / "raw").iterdir())
    target = args[1] if len(args) > 1 else REGISTER_DB
    db = build(snap, target)
    print(f"{snap} -> {target}")
    for label, sql in [
        ("products", "SELECT list_status, COUNT(*), COUNT(issued_on) FROM product GROUP BY 1"),
        ("validity", "SELECT action, COUNT(*) FROM validity GROUP BY 1"),
        ("uses", "SELECT COUNT(*), COUNT(DISTINCT product_id) FROM product_use"),
        ("issues", "SELECT code, COUNT(*) FROM data_issue GROUP BY 1"),
    ]:
        print(label, db.execute(sql).fetchall())
