"""Select candidate questions from collected posts. Refuses to run once decisions are stored.

A candidate sentence must be a question of one of two kinds:
  status  it matches a status rule, i.e. asks whether a product is still permitted,
          registered, sold or usable, and it names a product from the register;
  advice  it asks what to use, and it or the thread title names a target: a pest,
          a disease or weeds. Questions about what somebody did, and questions about
          lime or fertiliser that name no target themselves, are left out.
Rules favour recall; people make the final decision (tables `question` and `review`).
"""
import re
import sqlite3
import sys

from agrifact import FORUM_DB, REGISTER_DB

RULES = {
    "withdrawn": r"wycofa\w*|wycofuj\w*",
    "expired": r"przetermin\w*|po termini\w*|termin\w* (?:ważnoś|waznos)\w*|(?:stracił|stracil|wygas)\w*",
    "registration": r"zarejestr\w*|rejestracj\w*|zezwoleni\w*|dopuszcz\w*",
    "legality": r"legaln\w*|nielegaln\w*|zakaz\w*|zabroni\w*|zakazan\w*",
    "deadline": r"do kiedy|jak długo|jak dlugo",
    "still": r"(?:można|mozna|mogę|moge|wolno|da się|da sie)\b.{0,40}\bjeszcze|jeszcze\b.{0,40}\b(?:można|mozna|mogę|moge|wolno|kupi\w*|dosta\w*|stosowa\w*|uży\w*|uzy\w*|sprzeda\w*)",
}
RULES = {name: re.compile(rf"\b(?:{rule})", re.IGNORECASE) for name, rule in RULES.items()}
OPENING = re.compile(
    r"^(?:\W*(?:witam|cześć|czesc|hej|panowie|koledzy|a|i|to|no)\W+)*"
    r"(?:czy|do kiedy|jak długo|jak dlugo|gdzie|kiedy|wie kto[śs]|kto wie|można|mozna|mogę|moge|ma kto[śs])\b",
    re.IGNORECASE,
)
REQUEST = re.compile(
    r"\b(?:co|czym|czego)\b.{0,60}\b(?:na|przeciw\w*|zwalcz\w*|pryska\w*|oprysk\w*|stosowa\w*|stosuje\w*|zastosowa\w*|"
    r"uży\w*|uzy\w*|poleca\w*|polecić|polecic|pozby\w*|zniszczy\w*|wytępi\w*|wytepi\w*|odstrasz\w*)"
    r"|\bjak(?:i|im|ie|a|ą|ich|iego|iej)\b.{0,40}\b(?:środ\w*|srod\w*|oprysk\w*|preparat\w*|herbicyd\w*|fungicyd\w*|insektycyd\w*|"
    r"zapraw\w*|trutk\w*|trucizn\w*|chemi\w*)"
    r"|\bjak\b.{0,40}\b(?:zwalcz\w*|pozby\w*|zniszczy\w*|wytępi\w*|wytepi\w*)"
    r"|\bzamiennik\w*|\bzamiast\b|\bpole[cć](?:\w*)\b.{0,60}\b(?:na|środ\w*|srod\w*|coś|cos)\b",
    re.IGNORECASE,
)
TARGET = re.compile(
    r"\b(?:chwa[sś]t|szkodnik|robak|robal|owad|grzyb|chorob|mszyc|drutow|stonk|p[ęe]drak|opuchlak|prz[ęe]dzior|wo[łl]k|"
    r"omacnic|[śs]limak|[śs]mietk|s[łl]odysz|chowacz|pche[łl]k|wciornast|skrzypionk|ploniark|nicie[nń]|turku[ćc]|rolnic[eę]\b|ptak|"
    r"g[ąa]sienic|m[ąa]czlik|kwieciak|nasionnic|li[śs]cio[lł]|muszk|szczur|mysz|myszy|nornic|kret|gryzoni|"
    r"zaraz|rdz[aęyą]|septori|m[ąa]czni|fuzari|parch|antraknoz|alternari|ple[śs][nń]|zgnili|zgorzel|[łl]amliwo|"
    r"plamisto|chwo[śs]cik|rizoktoni|"
    r"perz|miot[łl]|chwastnic|komos|przytuli|samosiew|samosiej|owsik|owies g[łl]uch|ows\w* g[łl]uch|ostro[żz]|oset|osty|ostu|"
    r"skrzyp|szczaw|rumian|cha?ber|chabr|mlecz|mniszek|pokrzyw|fio[łl]|powój|powoj|bodzisz|jasnot|rzepich|prosowat|"
    r"psiank|tasznik|gorczyc|gwiazdnic|mak\b|maki\b|maku\b|dwuli[śs]ci|jednoli[śs]ci|szarłat|[żz][óo][łl]tlic|stok[łl]os)\w*",
    re.IGNORECASE,
)
PAST = re.compile(r"\b\w+(?:[łl]e[śs]|[łl]a[śs]|li[śs]cie|[łl]y[śs]cie)\b|\bby[łl]\w* (?:pryskan|stosowan)\w*", re.IGNORECASE)
OTHER_TOPIC = re.compile(r"\b(?:wap[nń]|nawoz|nawóz|nawo[żz]|dolomit|kred[aęy]|saletr|mocznik|obornik|gnojowic|cena|ceny|cen[ęe]|kosztuj)\w*", re.IGNORECASE)
PRODUCT_CARD = "Nazwa handlowa produktu:"  # created by the portal, not by farmers


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[?!])\s+|(?<=[^\d\W]{2}\.)\s+", text) if s.strip()]


def product_names(con):
    """First words of register names; shorter ones are mostly ordinary Polish words."""
    words = (name.split()[0].lower() for (name,) in con.execute("SELECT name FROM product"))
    return {w for w in words if len(w) >= 4}


def candidates(text, title="", names=frozenset()):
    """Yield (kind, sentence, rule names)."""
    if text.startswith(PRODUCT_CARD):
        return
    for sentence in sentences(text):
        if "?" not in sentence and not OPENING.match(sentence):
            continue
        hits = [name for name, rule in RULES.items() if rule.search(sentence)]
        if hits and names & set(re.findall(r"[^\W\d_]{4,}", sentence.lower())):
            yield "status", sentence, "+".join(hits)
        if not REQUEST.search(sentence) or PAST.search(sentence):
            continue
        if TARGET.search(sentence):
            yield "advice", sentence, "request+sentence"
        elif TARGET.search(title) and not OTHER_TOPIC.search(sentence + " " + title):
            yield "advice", sentence, "request+title"


if __name__ == "__main__":
    con = sqlite3.connect(FORUM_DB, timeout=60)
    if con.execute("SELECT 1 FROM question WHERE decision IS NOT NULL").fetchone():
        sys.exit("The questions have been selected and are frozen.")
    names = product_names(sqlite3.connect(REGISTER_DB))
    posts = con.execute("SELECT p.id, p.text, t.title FROM post p JOIN thread t ON t.id = p.thread_id").fetchall()
    con.execute("DELETE FROM question WHERE decision IS NULL")
    for pid, text, title in posts:
        con.executemany(
            "INSERT INTO question (post_id, kind, text, matched_rule) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
            [(pid, kind, s, rule) for kind, s, rule in candidates(text, title, names)],
        )
    con.commit()
    print(len(posts), "posts", con.execute("SELECT kind, COUNT(*) FROM question GROUP BY kind").fetchall())
