"""Collect public posts from the Agrofoto forum into data/pl-ppp-validity-forum.sqlite.

Usage: python -m agrifact.collect [MAX_THREADS]

Only section and thread pages are requested, never search, profile or query-string
URLs, which the site's robots.txt disallows. Interrupted runs can be resumed.
"""
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup

from agrifact import FORUM_DB

BASE = "https://www.agrofoto.pl"
USER_AGENT = "pl-research-crawler/0.1"
DELAY = 3.0
ALLOWED = re.compile(rf"^{re.escape(BASE)}/forum/(forum|topic)/\d+-[^/?#]*/(page/\d+/)?$")
PROTECTION = [
    "406-akarycydy", "407-desykanty", "408-fungicydy", "409-herbicydy", "410-insektycydy",
    "411-regulatory-wzrostu", "404-szkodniki", "47-pielegnacja-roslin",
]
CROPS = [
    "41-zboza", "175-pszenica", "176-pszenzyto", "177-zyto", "178-jeczmien", "179-owies",
    "180-kukurydza", "400-sorgo", "42-oleiste", "433-rzepak", "43-okopowe", "442-buraki-cukrowe",
    "443-ziemniaki", "181-straczkowe", "182-warzywa", "430-czosnek", "431-kapusta", "432-pomidory",
    "183-owoce", "434-grusze", "435-jablka", "436-porzeczki", "437-sliwy", "438-truskawki",
    "439-borowki", "440-wisnie", "441-maliny", "184-szkolkarstwo", "185-inne-uprawy",
    "44-laki-i-pastwiska",
]
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE = re.compile(r"(?<!\d)(?:\+?48[ -]?)?(?:\d{3}[ -]?\d{3}[ -]?\d{3}|\d{2}[ -]\d{3}[ -]\d{2}[ -]\d{2})(?!\d)")
MENTION = re.compile(r"(?<![\w.])@ ?\w[\w.-]*|\b\w[\w-]*@(?!\w)")
# "Edytowane 8 Marca 2016 przez <user>", sometimes followed by a moderator's remark; always at the end.
EDIT_NOTE = re.compile(r"\s*\bEdytowan[ey] \d{1,2} \w+(?: \d{4})? przez .*$", re.DOTALL)
QUOTED = re.compile(r"\b(?=\w*[\d_])\w+(?= napisa[łl]a?:)")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=40) as response:
        return response.read().decode("utf-8", errors="replace")


def fetch(url):
    if not ALLOWED.match(url):
        raise ValueError(f"URL outside the allowed scope: {url}")
    for attempt in range(3):
        time.sleep(DELAY * (1 + 5 * attempt))
        try:
            return BeautifulSoup(get(url), "html.parser")
        except urllib.error.HTTPError as error:
            if error.code in (403, 404, 410):
                return None  # closed or removed: do not insist
            if attempt == 2:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise


def page_count(soup):
    node = soup.select_one("[data-pages]")
    return int(node["data-pages"]) if node else 1


def page_url(url, n):
    return url if n == 1 else f"{url}page/{n}/"


def mask(text):
    text = QUOTED.sub("[user]", EDIT_NOTE.sub("", text))
    return MENTION.sub("[user]", PHONE.sub("[phone]", EMAIL.sub("[email]", text)))


def parse_posts(soup):
    """Yield (external id, time, text) without any author information."""
    for node in soup.select("[data-commentid]"):
        body = node.select_one("[data-role=commentContent]")
        stamp = node.select_one("time[datetime]")
        if not body or not stamp:
            continue
        for quoted in body.select("blockquote, .ipsQuote, script, style"):
            quoted.decompose()
        for mention in body.select("a[data-mentionid]"):
            mention.replace_with("[user]")
        text = mask(re.sub(r"\s+", " ", body.get_text(" ")).strip())
        if text:
            yield node["data-commentid"], stamp["datetime"], text


def list_threads(soup):
    for link in soup.select("li[data-rowid] a[href*='/forum/topic/'][title]"):
        url = re.split(r"[?#]", link["href"])[0]
        title = link["title"].strip()
        if ALLOWED.match(url) and "/page/" not in url and not title.startswith("Przejdź do"):
            yield url, title


def open_db(path):
    con = sqlite3.connect(path)
    con.executescript(Path(__file__).with_name("forum.sql").read_text(encoding="utf-8"))
    return con


def collect_pages(con, sections, limit, first_only=False):
    unfinished = "pages_total IS NULL" if first_only else "(pages_total IS NULL OR pages_done < pages_total)"
    marks = ", ".join("?" * len(sections))
    todo = con.execute(
        f"SELECT id, url, pages_done FROM thread WHERE {unfinished} AND section IN ({marks}) "
        "ORDER BY id LIMIT ?", (*sections, limit),
    ).fetchall()
    for i, (tid, url, done) in enumerate(todo, start=1):
        n, pages = done + 1, done + 1
        while n <= pages:
            soup = fetch(page_url(url, n))
            if soup is None:
                con.execute("UPDATE thread SET pages_total = pages_done WHERE id = ?", (tid,))
                con.commit()
                break
            pages = page_count(soup)
            for k, (ext, stamp, text) in enumerate(parse_posts(soup)):
                con.execute(
                    "INSERT INTO post (thread_id, external_id, url, posted_at, is_first, text, fetched_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                    (tid, ext, f"{url}#findComment-{ext}", stamp, int(n == 1 and k == 0), text, now()),
                )
            con.execute("UPDATE thread SET pages_total = ?, pages_done = ? WHERE id = ?", (pages, n, tid))
            con.commit()
            n += 1
            if first_only:
                break
        if i % 25 == 0:
            print(f"{i}/{len(todo)} threads, {con.execute('SELECT COUNT(*) FROM post').fetchone()[0]} posts", flush=True)


def main(limit):
    con = open_db(FORUM_DB)
    robots = get(f"{BASE}/robots.txt")
    if re.search(r"(?im)^disallow:\s*(/|/forum/?|/forum/(forum|topic)/?\**)\s*$", robots):
        sys.exit("robots.txt no longer allows collection.")
    con.execute(
        "INSERT INTO source (name, base_url, robots_txt, robots_on) VALUES ('Agrofoto', ?, ?, ?) "
        "ON CONFLICT (name) DO NOTHING", (BASE, robots, now()),
    )
    source = con.execute("SELECT id FROM source WHERE name = 'Agrofoto'").fetchone()[0]

    for section in PROTECTION + CROPS:
        url, n, pages = f"{BASE}/forum/forum/{section}/", 1, 1
        while n <= pages:
            soup = fetch(page_url(url, n))
            if soup is None:
                break
            pages = page_count(soup)
            con.executemany(
                "INSERT INTO thread (source_id, section, url, title) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (url) DO NOTHING",
                [(source, section, u, t) for u, t in list_threads(soup)],
            )
            con.commit()
            n += 1
        print(section, con.execute("SELECT COUNT(*) FROM thread WHERE section = ?", (section,)).fetchone()[0], flush=True)

    # Plant protection threads are read in full, crop threads only up to the first page,
    # which holds the opening question.
    collect_pages(con, PROTECTION, limit)
    collect_pages(con, CROPS, limit, first_only=True)
    print("done", con.execute("SELECT COUNT(*) FROM post").fetchone()[0], "posts")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else -1)
