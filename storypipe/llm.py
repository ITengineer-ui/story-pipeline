"""Model access: any OpenAI-compatible endpoint, or a scripted stand-in for tests.

Only plain chat completions are used - no native tool-calling - so this works
with every server and every model (vLLM, Ollama, llama.cpp, hosted APIs) and
survives a model swap without code changes.
"""
from __future__ import annotations

import json
import re
import urllib.request
from collections.abc import Callable
from typing import Protocol


class LLM(Protocol):
    def complete(self, messages: list[dict], *, json_mode: bool = False) -> str: ...


class OpenAICompatible:
    def __init__(self, base_url: str, model: str, api_key: str | None = None,
                 temperature: float = 0.1, timeout: float = 180, max_tokens: int = 2000):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model, self.api_key, self.temperature = model, api_key, temperature
        self.timeout, self.max_tokens = timeout, max_tokens

    def complete(self, messages: list[dict], *, json_mode: bool = False) -> str:
        body = {"model": self.model, "messages": messages, "temperature": self.temperature,
                "max_tokens": self.max_tokens}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), headers=headers)
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            data = json.loads(r.read())
        return data["choices"][0]["message"].get("content") or ""


class Scripted:
    """Replays answers (list) or computes them (callable ``messages -> str``). Records every call."""

    def __init__(self, script: list[str] | Callable[[list[dict]], str]):
        self.script, self.calls = script, []

    def complete(self, messages: list[dict], *, json_mode: bool = False) -> str:
        self.calls.append(messages)
        if callable(self.script):
            return self.script(messages)
        return self.script.pop(0) if self.script else ""


def parse_json(text: str) -> dict:
    """Extract the first JSON object from a reply (tolerates ```json fences and chatter around it)."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)  # reasoning models
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    candidate = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    if not candidate:
        raise ValueError("no JSON object in model reply")
    return json.loads(candidate)
