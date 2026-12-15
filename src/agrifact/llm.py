"""Tested models, their prices, and one interface to their providers."""
import http.client
import json
import os
import ssl
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

import certifi

from agrifact import ROOT

MAX_OUTPUT = 8000


@dataclass(frozen=True)
class Model:
    name: str
    model_id: str
    url: str
    key: str
    price_in: float  # USD per million tokens
    price_out: float
    api: str = "chat"  # "chat" (Chat Completions) or "responses" (OpenAI)
    params: dict = field(default_factory=dict)

    def cost(self, tokens_in, tokens_out):
        return (tokens_in * self.price_in + tokens_out * self.price_out) / 1e6


GEMINI = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
BLIXILD = "https://api.blixild.com/v1/chat/completions"
MEDIUM = {"reasoning_effort": "medium"}  # all models reason at medium effort, with their provider's default sampling
MODELS = {m.name: m for m in [  # prices read on 2026-12-13 and 2026-12-14
    Model("gpt", "gpt-6.1-terra", "https://api.openai.com/v1/responses", "OPENAI_API_KEY", 1.00, 5.00,
          "responses", {"reasoning": {"effort": "medium"}}),
    Model("gemini", "gemini-3.8-flash", GEMINI, "GEMINI_API_KEY", 0.75, 3.75, params=MEDIUM),
    Model("qwen", "qwen3.8-27b", BLIXILD, "BLIXILD_API_KEY", 0.20, 1.50, params=MEDIUM),
    Model("bielik", "bielik-11b-v3.2", BLIXILD, "BLIXILD_API_KEY", 0.20, 0.50, params=MEDIUM),
]}
PARALLEL = {"BLIXILD_API_KEY": threading.Semaphore(2)}  # requests at once that the provider allows per key
TLS = ssl.create_default_context(cafile=certifi.where())  # the Windows store may hold expired certificates


class ApiError(Exception):
    pass


def load_keys(path=ROOT / ".env"):
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if value.strip() and not name.strip().startswith("#"):
                os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


def post(url, key, body, attempts=5):
    data = json.dumps(body).encode()
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=300, context=TLS) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:500]
            if error.code not in (408, 409, 429, 500, 502, 503, 504) or attempt == attempts - 1:
                raise ApiError(f"HTTP {error.code}: {detail}") from None
        except (OSError, http.client.HTTPException, json.JSONDecodeError) as error:
            if attempt == attempts - 1:
                raise ApiError(repr(error)) from None
        time.sleep(2 ** attempt * 2)


def usage(model, reply):
    """Input and output tokens. Some providers leave reasoning out of the output count, not out of the total."""
    used = reply.get("usage") or {}
    tokens_in = used.get("input_tokens", used.get("prompt_tokens", 0))
    tokens_out = used.get("output_tokens", used.get("completion_tokens", 0))
    return tokens_in, max(tokens_out, used.get("total_tokens", 0) - tokens_in)


def converse(model, system, user, send, tools=None, run_tool=None, rounds=5):
    """Ask once, or let the model call tools for a limited number of rounds.

    `send(body)` performs one request and records its cost. Returns (text, finish reason).
    """
    if model.api == "responses":
        return _responses(model, system, user, send, tools, run_tool, rounds)
    return _chat(model, system, user, send, tools, run_tool, rounds)


def _arguments(text):
    try:
        value = json.loads(text or "{}")
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _chat(model, system, user, send, tools, run_tool, rounds):
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    for turn in range(rounds + 1):
        body = {"model": model.model_id, "messages": messages, "max_tokens": MAX_OUTPUT, **model.params}
        if tools:
            body["tools"] = [{"type": "function", "function": tool} for tool in tools]
            body["tool_choice"] = "auto" if turn < rounds else "none"
        choice = send(body)["choices"][0]
        message = choice["message"]
        calls = message.get("tool_calls") or []
        if not calls or turn == rounds:
            return message.get("content") or "", choice.get("finish_reason")
        # The message goes back unchanged: Gemini attaches a signature to its tool calls.
        messages.append({k: v for k, v in message.items() if v is not None})
        for call in calls:
            result = run_tool(call["function"]["name"], _arguments(call["function"].get("arguments")))
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})


def _responses(model, system, user, send, tools, run_tool, rounds):
    items = [{"role": "user", "content": user}]
    for turn in range(rounds + 1):
        body = {"model": model.model_id, "instructions": system, "input": items, "store": False,
                "max_output_tokens": MAX_OUTPUT, **model.params}
        if tools:
            body["tools"] = [{"type": "function", "strict": False, **tool} for tool in tools]
            body["tool_choice"] = "auto" if turn < rounds else "none"
        reply = send(body)
        calls = [item for item in reply["output"] if item["type"] == "function_call"]
        if not calls or turn == rounds:
            text = "".join(part.get("text", "") for item in reply["output"] if item["type"] == "message"
                           for part in item["content"])
            return text, (reply.get("incomplete_details") or {}).get("reason") or reply.get("status")
        items = items + reply["output"]
        for call in calls:
            result = run_tool(call["name"], _arguments(call.get("arguments")))
            items.append({"type": "function_call_output", "call_id": call["call_id"], "output": result})
