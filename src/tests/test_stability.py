import sqlite3

from agrifact.stability import stability


class Names:
    def group(self, name):
        return "none" if name == "Stary" else "buy_and_use"


def test_same_result_is_counted_only_if_all_runs_agree():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE answer (run, model, setting, question_id, kind, verdict, products)")
    db.executemany("INSERT INTO answer VALUES (?, 'm', 'llm', ?, ?, ?, ?)", [
        ("full", "S1", "status", "yes", None), ("repeat1", "S1", "status", "yes", None), ("repeat2", "S1", "status", "yes", None),
        ("full", "S2", "status", "yes", None), ("repeat1", "S2", "status", "no", None), ("repeat2", "S2", "status", "yes", None),
        ("full", "S3", "status", "yes", None),
        ("full", "F1", "advice", None, '["Stary"]'), ("repeat1", "F1", "advice", None, '["Nowy", "Stary"]'),
        ("repeat2", "F1", "advice", None, '["Stary"]')])
    assert stability(db, Names()) == {("status", "m", "llm"): [1, 2], ("advice", "m", "llm"): [1, 1]}
