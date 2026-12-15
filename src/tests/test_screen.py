from agrifact.screen import candidates


def rules(text):
    return [rule for kind, _, rule in candidates(text, names={"dursban", "reglone", "topsin"}) if kind == "status"]


def advice(text, title=""):
    return [s for kind, s, _ in candidates(text, title) if kind == "advice"]


def test_advice_questions_are_found():
    assert advice("Witam, co na odstraszenie żurawi i chwasty?")
    assert advice("Znacie jakieś zamienniki Dursbanu do pozbycia się pędraków?")
    assert advice("Co polecacie na to?", title="Mszyce na śliwkach")


def test_fertiliser_advice_is_ignored():
    assert advice("Jakie wapno polecacie na lekką glebę?", title="Wapno granulowane") == []
    assert advice("Polecam Karate na mszyce.") == []


def test_status_questions_are_found():
    assert rules("Witam. Czy dursban można jeszcze kupić?") == ["still"]
    assert rules("do kiedy stosować reglone") == ["deadline"]
    assert rules("Mam stary środek. Topsin już wycofali?") == ["withdrawn"]


def test_other_text_is_ignored():
    assert rules("Dursban wycofali w zeszłym roku.") == []
    assert rules("Jaka dawka na hektar?") == []
    assert rules("Nazwa handlowa produktu: X. Termin ważności zezwolenia? 2020") == []


def test_status_needs_a_product_from_the_register():
    assert rules("Do kiedy można siać żyto?") == []


def test_advice_needs_a_target_and_asks_for_a_product():
    assert advice("Jaki oprysk?", title="Żółte liście") == []
    assert advice("Czym pryskałeś na miotłę?") == []
    assert advice("Co na to powiedzą rolnicy?") == []
