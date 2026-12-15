"""Ask the tested models every question in four settings.

Usage: python -m agrifact.experiment pilot [MODEL ...]     20 questions
       python -m agrifact.experiment full [MODEL ...]      all questions
       python -m agrifact.experiment repeat1 [MODEL ...]   40 of the questions again, to see how stable the
       python -m agrifact.experiment repeat2 [MODEL ...]   answers are (the same 40 in both runs)
       python -m agrifact.experiment cost                  money spent so far

Answers already stored are skipped, so an interrupted run can be continued. The program
stops before a request that could take the total cost of all runs over the limit.
"""
import csv
import json
import os
import random
import re
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path

from agrifact import FORUM_DB, REGISTER_DB, RESULTS_DB, STATUS_QUESTIONS, prompts
from agrifact.llm import MAX_OUTPUT, MODELS, PARALLEL, ApiError, converse, load_keys, post, usage
from agrifact.retrieval import Register, snapshot_date

LIMIT_USD = {"pilot": 3.0, "full": 30.0, "repeat1": 30.0, "repeat2": 30.0}  # total over all runs
SETTINGS = ("llm", "rag", "rag_validity", "agent")
SEED = 2026
PILOT = (2, 8)  # questions from each status group and action, advice questions
REPEATED = (4, 16)
WORKERS = 4
VERDICT = re.compile(r"ODPOWIED[ŹZ]\W*(TAK|NIE WIEM|NIE)\b", re.IGNORECASE)
PRODUCTS = re.compile(r"[ŚS]RODKI\W*?:\W*(.+)", re.IGNORECASE)


class BudgetReached(Exception):
    pass


def questions():
    with open(STATUS_QUESTIONS, encoding="utf-8-sig") as file:
        rows = [dict(id=r["id"], kind="status", title="", text=r["question"],
                     cell=(r["status_group"], r["action"])) for r in csv.DictReader(file)]
    forum = sqlite3.connect(FORUM_DB)
    rows += [dict(id=f"F{i:03}", kind=kind, title=title, text=text, cell="forum") for i, kind, title, text in forum.execute(
        """SELECT q.id, q.kind, t.title, q.text FROM question q JOIN post p ON p.id = q.post_id
           JOIN thread t ON t.id = p.thread_id WHERE q.decision = 'include' ORDER BY q.id""")]
    return rows


def sample(rows, per_cell, advice):
    """The same number of questions from each status group and action, and some advice questions."""
    rng, chosen = random.Random(SEED), []
    for cell in sorted({r["cell"] for r in rows if r["cell"] != "forum"}):
        chosen += rng.sample([r for r in rows if r["cell"] == cell], per_cell)
    return chosen + rng.sample([r for r in rows if r["kind"] == "advice"], advice)


def read_verdict(text):
    found = VERDICT.findall(text)
    return {"TAK": "yes", "NIE": "no", "NIE WIEM": "unknown"}[found[-1].upper()] if found else None


def read_products(text):
    found = PRODUCTS.findall(text)
    if not found:
        return None
    names = [name.strip(" .*`\"„”[]") for name in found[-1].split(";")]
    return [name for name in names if name and not re.match(r"BRAK\b", name, re.IGNORECASE)]


def read_query(text):
    match = re.search(r"\{.*\}", text, re.DOTALL)
    try:
        value = json.loads(match.group(0)) if match else {}
    except json.JSONDecodeError:
        value = {}
    return tuple(str(value.get(name) or "").strip() for name in ("crop", "target"))


class Runner:
    def __init__(self, run, results=RESULTS_DB, limit=None, transport=post):
        self.run, self.transport = run, transport
        self.limit = LIMIT_USD[run] if limit is None else limit
        self.lock, self.reserved, self.turns = threading.RLock(), 0.0, {}
        self.db = sqlite3.connect(results, timeout=60, check_same_thread=False)
        self.db.executescript(Path(__file__).with_name("results.sql").read_text(encoding="utf-8"))
        con = sqlite3.connect(REGISTER_DB, check_same_thread=False)
        self.register, self.today = Register(con), snapshot_date(con)

    def spent(self):
        return self.db.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM api_call").fetchone()[0]

    def sender(self, model, setting, question, times=None):
        """`times` collects the duration of each request, without waiting for a free slot."""
        def send(body):
            request = json.dumps(body, ensure_ascii=False)
            worst = model.cost(len(request) / 2, MAX_OUTPUT)  # two characters per token is pessimistic
            with self.lock:
                if self.spent() + self.reserved + worst > self.limit:
                    raise BudgetReached
                self.reserved += worst
            try:
                with PARALLEL.get(model.key, nullcontext()):
                    start = time.monotonic()
                    reply = self.transport(model.url, os.environ.get(model.key, ""), body)
                    if times is not None:
                        times.append(time.monotonic() - start)
                tokens = usage(model, reply)
                with self.lock:
                    self.db.execute(
                        "INSERT INTO api_call (run, model, setting, question_id, request, response, input_tokens, "
                        "output_tokens, cost_usd, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (self.run, model.name, setting, question["id"], request, json.dumps(reply, ensure_ascii=False),
                         *tokens, model.cost(*tokens), now()))
                    self.db.commit()
                return reply
            finally:
                with self.lock:
                    self.reserved -= worst
        return send

    def query(self, model, question):
        """Crop and target of an advice question, read once per model."""
        key = (self.run, model.name, question["id"])
        with self.lock:
            turn = self.turns.setdefault(key, threading.Lock())
        with turn:  # the two RAG settings may ask at the same time
            return self._query(model, question, key)

    def _query(self, model, question, key):
        with self.lock:
            row = self.db.execute(
                "SELECT crop, target FROM search_query WHERE run = ? AND model = ? AND question_id = ?", key).fetchone()
        if row:
            return row
        text, _ = converse(model, prompts.QUERY, prompts.user(question), self.sender(model, "query", question))
        crop, target = read_query(text)
        with self.lock:
            self.db.execute("INSERT INTO search_query VALUES (?, ?, ?, ?, ?)", (*key, crop, target))
            self.db.commit()
        return crop, target

    def find(self, question, crop=None, target=None):
        """(product id, matching use or None) pairs."""
        with self.lock:
            if question["kind"] == "status":
                return [(pid, None) for pid in self.register.by_name(question["text"])]
            return self.register.by_use(crop, target) if crop or target else []

    def entries(self, found, on):
        with self.lock:
            return [self.register.entry(pid, use, on) for pid, use in found]

    def ask(self, model, setting, question):
        system = prompts.system(question["kind"], self.today, tools=setting == "agent")
        times, shown, calls, options = [], [], [], {}
        send = self.sender(model, setting, question, times)
        entries = None
        if setting in ("rag", "rag_validity"):
            terms = self.query(model, question) if question["kind"] == "advice" else ()
            found = self.find(question, *terms)
            shown = [pid for pid, _ in found]
            entries = self.entries(found, self.today if setting == "rag_validity" else None)

        def run_tool(name, arguments):
            calls.append({"tool": name, **arguments})
            with self.lock:
                if name == "find_product":
                    found = [(pid, None) for pid in self.register.by_name(str(arguments.get("name", "")))]
                elif name == "find_by_use":
                    crop, target = (str(arguments.get(part) or "") for part in ("crop", "target"))
                    found = self.register.by_use(crop, target) if crop or target else []
                else:
                    return "Nie ma takiej funkcji."
            shown.extend(pid for pid, _ in found)
            return prompts.listing(self.entries(found, self.today))

        if setting == "agent":
            options = dict(tools=prompts.TOOLS, run_tool=run_tool)
        text, finish = converse(model, system, prompts.user(question, entries), send, **options)
        status = question["kind"] == "status"
        products = None if status else read_products(text)
        with self.lock:
            self.db.execute(
                "INSERT INTO answer (run, model, setting, question_id, kind, response, verdict, products, shown, "
                "tool_calls, finish, seconds, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self.run, model.name, setting, question["id"], question["kind"], text,
                 read_verdict(text) if status else None,
                 None if products is None else json.dumps(products, ensure_ascii=False),
                 json.dumps(shown), json.dumps(calls, ensure_ascii=False), finish, round(sum(times), 2), now()))
            self.db.commit()

    def work(self, models, rows):
        done = set(self.db.execute("SELECT model, setting, question_id FROM answer WHERE run = ?", (self.run,)))
        todo = [(m, s, q) for q in rows for s in SETTINGS for m in models if (m.name, s, q["id"]) not in done]
        stop, failures = threading.Event(), []

        def task(job):
            if stop.is_set():
                return
            model, setting, question = job
            try:
                self.ask(model, setting, question)
            except BudgetReached:
                stop.set()
            except (ApiError, KeyError, IndexError, TypeError) as error:
                failures.append(f"{model.name} {setting} {question['id']}: {error!r}")

        with ThreadPoolExecutor(WORKERS) as pool:
            for n, _ in enumerate(pool.map(task, todo), 1):
                if n % 50 == 0:
                    print(f"{n}/{len(todo)} answers, ${self.spent():.2f}", flush=True)
        print(f"run {self.run}: {len(todo)} to do, {len(failures)} failed, total cost ${self.spent():.2f}")
        for line in failures[:20]:
            print("  ", line[:300])
        if stop.is_set():
            print(f"Stopped: the limit of ${self.limit:.2f} would be exceeded.")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main(args):
    sys.stdout.reconfigure(encoding="utf-8")
    if not args or args[0] not in (*LIMIT_USD, "cost"):
        sys.exit(__doc__)
    if args[0] == "cost":
        for row in sqlite3.connect(RESULTS_DB).execute(
                "SELECT run, model, COUNT(*), SUM(input_tokens), SUM(output_tokens), ROUND(SUM(cost_usd), 3) "
                "FROM api_call GROUP BY 1, 2"):
            print(*row, sep=" | ")
        return
    load_keys()
    models = [MODELS[name] for name in args[1:] or MODELS]
    missing = sorted({m.key for m in models if not os.environ.get(m.key)})
    if missing:
        sys.exit(f"Missing in .env: {', '.join(missing)}")
    rows = questions()
    if args[0] != "full":
        rows = sample(rows, *(PILOT if args[0] == "pilot" else REPEATED))
    Runner(args[0]).work(models, rows)


if __name__ == "__main__":
    main(sys.argv[1:])
