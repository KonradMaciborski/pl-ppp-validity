"""Read-only SQL on a project database.

Usage: python -m agrifact.query            progress of the question collection
       python -m agrifact.query "SELECT * FROM question LIMIT 20" [forum|register]
"""
import sqlite3
import sys

from agrifact import FORUM_DB, REGISTER_DB

PROGRESS = """SELECT section, COUNT(*) AS threads,
    SUM(pages_total IS NOT NULL) AS read,
    (SELECT COUNT(*) FROM post p JOIN thread x ON x.id = p.thread_id WHERE x.section = t.section) AS posts
    FROM thread t GROUP BY section
    UNION ALL SELECT 'TOTAL', COUNT(*), SUM(pages_total IS NOT NULL),
    (SELECT COUNT(*) FROM post) FROM thread"""

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sql = sys.argv[1] if len(sys.argv) > 1 else PROGRESS
    name = sys.argv[2] if len(sys.argv) > 2 else "forum"
    uri = {"forum": FORUM_DB, "register": REGISTER_DB}[name].as_uri() + "?mode=ro"
    rows = sqlite3.connect(uri, uri=True, timeout=60).execute(sql)
    print(" | ".join(column[0] for column in rows.description))
    for row in rows:
        print(" | ".join("" if value is None else str(value) for value in row))
