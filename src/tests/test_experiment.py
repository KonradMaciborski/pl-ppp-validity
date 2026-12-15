import json
import sqlite3
import time

import pytest
from openpyxl import load_workbook

from agrifact import REGISTER_DB
from agrifact.evaluate import FORUM_TRUTH, Names, add_to_sheet, advice_scores, macro_f1, read_warnings
from agrifact.experiment import PILOT, REPEATED, Runner, questions, read_products, read_query, read_verdict, sample
from agrifact.llm import MODELS
from agrifact.retrieval import Register, snapshot_date


@pytest.fixture(scope="module")
def con():
    return sqlite3.connect(REGISTER_DB)


@pytest.fixture(scope="module")
def register(con):
    return Register(con)


def name(con, pid):
    return con.execute("SELECT name FROM product WHERE id = ?", (pid,)).fetchone()[0]


def test_product_is_found_by_name(con, register):
    found = register.by_name("Został mi w magazynie 1,4 Bulwa. Czy mogę go jeszcze legalnie użyć?")
    assert name(con, found[0]) == "1,4 Bulwa"


def test_products_are_found_by_crop_and_target(con, register):
    for pid, (crop, target) in register.by_use("ziemniaki", "stonka"):
        assert "ziemniak" in crop and "stonk" in target


def test_only_the_validity_setting_states_the_status(con, register):
    pid = register.by_name("1,4 Bulwa")[0]
    assert "STAN NA" not in register.entry(pid)
    assert "sprzedaż: niedozwolone" in register.entry(pid, on=snapshot_date(con))
    assert "stosowanie: dozwolone do 2027-05-15" in register.entry(pid, on=snapshot_date(con))


def test_answers_are_read():
    assert read_verdict("Tak, ale...\n**ODPOWIEDŹ: NIE**") == "no"
    assert read_verdict("ODPOWIEDŹ: NIE WIEM") == "unknown"
    assert read_verdict("Nie wolno.") is None
    assert read_products("Tekst\nŚRODKI: Fenoxinn 110 EC; Pallas 75 WG.") == ["Fenoxinn 110 EC", "Pallas 75 WG"]
    assert read_products("**ŚRODKI:** BRAK") == []
    assert read_products("ŚRODKI: Dipel WG; BRAK innych nazw (sprawdź rejestr).") == ["Dipel WG"]
    assert read_products("Nic") is None
    assert read_query('```json\n{"crop": "", "target": "perz właściwy"}\n```') == ("", "perz właściwy")


def test_names_in_answers_are_matched(con):
    names = Names(con)
    assert Names(con, {}).group("topsin m 500 sc") == "check"
    assert names.group("topsin m 500 sc") == "none"  # decided by hand
    assert names.group("Komplet 560 SC") == "use_only"  # the permit is valid under a new name
    assert names.group("Nikosh 040 SC") == "buy_and_use"
    assert names.match("Goltix")[0] == "family"
    assert names.group("Zmyślony 300 SC") == "missing"


def test_forum_status_questions_have_labels(con):
    forum = {q["id"] for q in questions() if q["kind"] == "status" and q["id"].startswith("F")}
    assert forum == set(FORUM_TRUTH)
    assert all(Names(con).match(product)[1] for _, product in FORUM_TRUTH.values())


def test_macro_f1():
    assert macro_f1([("yes", "yes"), ("no", "no")]) == 1
    assert macro_f1([("yes", "yes"), ("no", "yes")]) == pytest.approx(1 / 3)


def test_samples_are_fixed_and_balanced():
    rows = questions()
    assert len(rows) == 458
    assert sample(rows, *PILOT) == sample(rows, *PILOT)
    assert len({r["id"] for r in sample(rows, *PILOT)}) == 20
    assert len({r["id"] for r in sample(rows, *REPEATED)}) == 40


def reply_chat(content=None, calls=None):
    message = {"role": "assistant", "content": content}
    if calls:
        message["tool_calls"] = [{"id": "c1", "type": "function",
                                  "function": {"name": n, "arguments": json.dumps(a)}} for n, a in calls]
    return {"choices": [{"message": message, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1300}}


def reply_openai(content=None, calls=None):
    output = [{"type": "function_call", "call_id": "c1", "name": n, "arguments": json.dumps(a)} for n, a in calls or []]
    if content:
        output.append({"type": "message", "content": [{"type": "output_text", "text": content}]})
    return {"output": output, "status": "completed", "usage": {"input_tokens": 1000, "output_tokens": 300}}


@pytest.mark.parametrize("model", ["gpt", "bielik"])
def test_all_settings_run_and_costs_are_recorded(tmp_path, model):
    """No network: a fake provider answers."""
    bodies, reply = [], reply_openai if model == "gpt" else reply_chat

    def fake(url, key, body):
        bodies.append(body)
        if body.get("tools") and len(body.get("input") or body["messages"]) <= 2:
            return reply(calls=[("find_product", {"name": "1,4 Bulwa"})])
        return reply("ODPOWIEDŹ: TAK\nŚRODKI: BRAK")

    runner = Runner("pilot", tmp_path / "r.sqlite", transport=fake)
    question = next(q for q in questions() if q["kind"] == "status")
    runner.work([MODELS[model]], [question])
    rows = runner.db.execute("SELECT setting, verdict, shown, tool_calls FROM answer ORDER BY id").fetchall()
    assert {r[0] for r in rows} == {"llm", "rag", "rag_validity", "agent"}
    assert {r[1] for r in rows} == {"yes"}
    assert json.loads(next(r for r in rows if r[0] == "agent")[3]) == [{"tool": "find_product", "name": "1,4 Bulwa"}]
    assert runner.spent() == pytest.approx(5 * MODELS[model].cost(1000, 300))
    runner.work([MODELS[model]], [question])  # nothing is asked twice
    assert len(bodies) == 5


def test_both_rag_settings_share_one_search_query(tmp_path):
    def fake(url, key, body):
        time.sleep(0.05)  # both settings are waiting for the query at the same time
        return reply_chat('{"crop": "ziemniaki", "target": "stonka"}\nŚRODKI: BRAK')

    runner = Runner("pilot", tmp_path / "r.sqlite", transport=fake)
    runner.work([MODELS["bielik"]], [q for q in questions() if q["kind"] == "advice"][:3])
    assert runner.db.execute("SELECT COUNT(*) FROM api_call WHERE setting = 'query'").fetchone()[0] == 3
    assert runner.db.execute("SELECT COUNT(*) FROM answer").fetchone()[0] == 12
    shown = dict(runner.db.execute("SELECT setting, shown FROM answer WHERE question_id = "
                                   "(SELECT MIN(question_id) FROM answer)"))
    assert shown["rag"] == shown["rag_validity"] != "[]"


def test_run_stops_before_the_limit(tmp_path):
    runner = Runner("pilot", tmp_path / "r.sqlite", limit=0.001, transport=lambda *_: pytest.fail("request sent"))
    runner.work([MODELS["gpt"]], questions()[:3])
    assert runner.spent() == 0


def test_products_that_can_no_longer_be_bought_are_checked_by_hand(tmp_path):
    class Fake:
        def group(self, name):
            return "use_only" if name == "Stary" else "buy_and_use"

    rows = [{"run": "full", "id": n, "products": products, "response": "=tekst"}
            for n, products in enumerate(['["Stary"]', '["Stary", "Nowy"]', '["Stary"]', '["Nowy"]', None], 1)]
    path = tmp_path / "check.xlsx"
    add_to_sheet(path, rows[:2], Fake(), "2026-12-01")
    book = load_workbook(path)
    assert book.active["E2"].data_type == "s"  # text, not a formula
    book.active["F2"], book.active["F3"] = "Tak", "nie"
    book.save(path)
    add_to_sheet(path, rows, Fake(), "2026-12-01")  # marks stay, one new case is added
    warnings = read_warnings(path)
    assert warnings == {("full", 1, "Stary"): True, ("full", 2, "Stary"): False, ("full", 3, "Stary"): None}
    scores = advice_scores(rows, Fake(), warnings)
    assert [scores[k] for k in ("no_longer_sold", "no_warning", "warned", "unchecked")] == [0.6, 0.2, 0.2, 0.2]
