"""When products without an end date left the register, and how long others could still be used after that.

Usage: python -m agrifact.removals

The ministry lists removed products under headings with the month of removal. The register database does
not need this month; it supports the hand decisions on products for which no last day of use is given.
"""
import re
import sys

import xlrd

from agrifact import ROOT

SOURCE = ROOT / "data" / "raw" / "2026-12-01" / "zmiany_rejestru.xls"
MONTHS = ("styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec", "sierpień", "wrzesień", "październik",
          "listopad", "grudzień")


def removals(path=SOURCE):
    """Yield (name, permit number, (year, month) of removal, last day of use or None)."""
    book = xlrd.open_workbook(path)
    sheet = book.sheet_by_name("Produkty usunięte z rejestru")
    year = month = None
    for i in range(2, sheet.nrows):
        row = sheet.row_values(i)
        if str(row[2]).strip():
            last = xlrd.xldate_as_datetime(float(row[6]), book.datemode).date() if row[6] != "" else None
            yield str(row[1]).strip(), str(row[2]).strip(), (year, month), last
            continue
        heading = " ".join(str(v) for v in row if v != "").strip().lower()
        if re.fullmatch(r"4\d{4}(\.0)?", heading):  # later headings are dates, not words
            day = xlrd.xldate_as_datetime(float(heading), book.datemode)
            year, month = day.year, day.month
        else:
            year = int(found[0]) if (found := re.findall(r"20\d\d", heading)) else year
            month = next((n for n, name in enumerate(MONTHS, 1) if name in heading), month)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    rows = list(removals())
    undated = [removed for _, _, removed, last in rows if last is None]
    later = [(last.year - y) * 12 + last.month - m for _, _, (y, m), last in rows if last]
    print(f"{len(undated)} products without a last day of use, the latest removed in {max(undated)}")
    print(f"{len(later)} with one: use ended by the month of removal for {sum(n <= 0 for n in later)}, "
          f"at most {max(later)} months later for the others")


if __name__ == "__main__":
    main()
