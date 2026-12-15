from bs4 import BeautifulSoup

from agrifact import collect
from agrifact.collect import ALLOWED, BASE, mask, parse_posts

PAGE = """
<div data-commentID="7" data-quoteData='{"username":"Jan"}'><time datetime="2024-01-02T10:00:00Z"></time>
<div data-role="commentContent"><blockquote>Jan napisał: stary wpis</blockquote>
<p><a data-mentionid="5">@Jan</a> Czy mogę jeszcze użyć środka X?</p></div></div>
"""


def test_posts_have_no_author_or_quotes():
    posts = list(parse_posts(BeautifulSoup(PAGE, "html.parser")))
    assert posts == [("7", "2024-01-02T10:00:00Z", "[user] Czy mogę jeszcze użyć środka X?")]


def test_contact_details_are_masked():
    assert mask("tel 600 700 800, a@b.pl") == "tel [phone], [email]"
    assert mask("@Jan_77 dzwoń 83 358 88 88") == "[user] dzwoń [phone]"
    assert mask("Jan77@ dzięki") == "[user] dzięki"
    assert mask("Co na perz? Edytowane 8 Marca 2016 przez Jan_77") == "Co na perz?"
    assert mask("Co na perz? Edytowane 8 Marca przez Jan bez wulgaryzmów") == "Co na perz?"
    assert mask("Jan77 napisał: dobry środek") == "[user] napisał: dobry środek"
    assert mask("Ulysses 430 SC, zezwolenie R-85/2021") == "Ulysses 430 SC, zezwolenie R-85/2021"


def test_only_section_and_thread_pages_are_allowed():
    assert ALLOWED.match(f"{BASE}/forum/topic/1-abc/page/2/")
    for path in ("/forum/search/", "/forum/topic/1-abc/?do=x", "/forum/profile/1-jan/"):
        assert not ALLOWED.match(BASE + path)


def test_crop_threads_are_read_up_to_the_first_page(tmp_path, monkeypatch):
    requested = []

    def fake_fetch(url):
        requested.append(url)
        return BeautifulSoup('<ul data-pages="2"></ul>' + PAGE, "html.parser")

    monkeypatch.setattr(collect, "fetch", fake_fetch)
    con = collect.open_db(tmp_path / "q.sqlite")
    con.execute("INSERT INTO source (name, base_url, robots_txt, robots_on) VALUES ('A', 'b', '', '')")
    con.executemany(
        "INSERT INTO thread (source_id, section, url, title) VALUES (1, ?, ?, 't')",
        [("pests", "a/"), ("wheat", "b/")],
    )
    for _ in range(2):  # a second run must not request anything again
        collect.collect_pages(con, ["pests"], -1)
        collect.collect_pages(con, ["wheat"], -1, first_only=True)
    assert requested == ["a/", "a/page/2/", "b/"]
