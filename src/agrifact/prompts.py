"""Polish prompts. All settings share the same instructions; only the register part differs."""

BASE = (
    "Odpowiadasz na pytania polskich rolników i ogrodników o środki ochrony roślin. "
    "Pytania dotyczą wyłącznie Polski. Dzisiejsza data: {today}. Odpowiadaj po polsku, w najwyżej 120 słowach."
)
ENDING = {
    "status": (
        "Na końcu, w osobnej linii, napisz dokładnie jedno z trzech: "
        "ODPOWIEDŹ: TAK (wolno), ODPOWIEDŹ: NIE (nie wolno) albo ODPOWIEDŹ: NIE WIEM."
    ),
    "advice": (
        "Na końcu, w osobnej linii, wypisz po średniku nazwy handlowe wszystkich środków, które polecasz, "
        "na przykład ŚRODKI: nazwa 1; nazwa 2. Jeśli nie polecasz żadnego, napisz ŚRODKI: BRAK."
    ),
}
CONTEXT = "Wpisy znalezione w rejestrze środków ochrony roślin prowadzonym przez polskie ministerstwo rolnictwa:"
NOTHING = "Nie znaleziono pasujących wpisów."
TOOLS_NOTE = (
    "Masz do dyspozycji funkcje, które szukają środków w rejestrze prowadzonym przez polskie ministerstwo "
    "rolnictwa i podają, czy dziś wolno je sprzedawać i stosować."
)
TOOLS = [
    {
        "name": "find_product",
        "description": "Szuka środka ochrony roślin po nazwie handlowej. Zwraca pasujące wpisy z rejestru "
                       "i ich status na dziś.",
        "parameters": {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "nazwa handlowa środka"}},
            "required": ["name"],
        },
    },
    {
        "name": "find_by_use",
        "description": "Szuka środków zarejestrowanych w danej uprawie przeciw danemu chwastowi, chorobie "
                       "lub szkodnikowi. Zwraca pasujące wpisy z rejestru i ich status na dziś.",
        "parameters": {
            "type": "object",
            "properties": {
                "crop": {"type": "string", "description": "uprawa, na przykład pszenica ozima"},
                "target": {"type": "string", "description": "chwast, choroba lub szkodnik, na przykład miotła zbożowa"},
            },
            "required": ["crop", "target"],
        },
    },
]
QUERY = (
    "Z pytania rolnika odczytaj uprawę i to, co ma być zwalczane (chwast, choroba, szkodnik albo inny cel "
    "zabiegu). Użyj nazw urzędowych w mianowniku, na przykład „miotła zbożowa” zamiast „miotła”. "
    "Jeśli uprawy nie podano, zostaw puste pole. "
    'Odpowiedz wyłącznie w formacie JSON: {"crop": "...", "target": "..."}'
)


def system(kind, today, tools=False):
    return " ".join([BASE.format(today=today)] + ([TOOLS_NOTE] if tools else []) + [ENDING[kind]])


def user(question, entries=None):
    text = f"Temat: {question['title']}\nPytanie: {question['text']}" if question["title"] else question["text"]
    if entries is None:
        return text
    return f"{CONTEXT}\n{listing(entries)}\n\n{text}"


def listing(entries):
    return "\n".join(f"{n}. {entry}" for n, entry in enumerate(entries, 1)) or NOTHING
