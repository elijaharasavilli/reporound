"""Talk to free AI models (Gemini first, Groq as backup) through their OpenAI-compatible APIs.

Rules: never raise, never hang. Busy (429/503), retired (404) or broken models are skipped
and the next model is tried. If every model fails, the caller gets None and uses its no-AI path.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

import httpx

from .config import Provider, Settings


@dataclass
class AIReply:
    data: dict
    provider: str
    model: str
    seconds: float


def _extract_json(text: str) -> dict | None:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        out = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return out if isinstance(out, dict) else None


def _reply_text(r: httpx.Response) -> str:
    try:
        choices = r.json().get("choices") or []
        return ((choices[0].get("message") or {}).get("content") or "") if choices else ""
    except (ValueError, AttributeError, IndexError):
        return ""


class AI:
    """chat_json(system, user) → dict, trying every provider and model in order."""

    def __init__(self, cfg: Settings, transport: httpx.BaseTransport | None = None):
        self.cfg = cfg
        self.transport = transport
        self.cooldown: dict[str, float] = {}  # model → time when it may be used again
        self.last_error = ""

    @property
    def enabled(self) -> bool:
        return bool(self.cfg.providers)

    def _post(self, p: Provider, model: str, messages: list[dict], max_tokens: int, json_mode: bool) -> httpx.Response:
        body: dict = {"model": model, "messages": messages, "temperature": 0.3, "max_tokens": max_tokens}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        with httpx.Client(transport=self.transport, timeout=self.cfg.ai_timeout) as c:
            return c.post(p.base_url.rstrip("/") + "/chat/completions", json=body,
                          headers={"Authorization": f"Bearer {p.api_key}", "Content-Type": "application/json"})

    def _try(self, p: Provider, model: str, messages: list[dict], max_tokens: int, required: tuple[str, ...]) -> AIReply | None:
        """One model. Busy → short cooldown, broken/retired → long cooldown. Returns None to move on."""
        key = f"{p.name}:{model}"
        for json_mode in (True, False):  # some models reject response_format; retry once without it
            t0 = time.time()
            try:
                r = self._post(p, model, messages, max_tokens, json_mode)
            except httpx.HTTPError as e:
                self.last_error = f"{key}: {type(e).__name__}"
                return None
            if r.status_code == 400 and json_mode:
                continue
            if r.status_code >= 400:
                busy = r.status_code in (429, 500, 502, 503, 504)
                wait = r.headers.get("retry-after", "")
                pause = (float(wait) if wait.replace(".", "", 1).isdigit() else 30) if busy else 3600  # 401 bad key, 404 retired
                self.cooldown[key] = time.time() + pause
                self.last_error = f"{key}: {'busy ' if busy else ''}HTTP {r.status_code}"
                return None
            data = _extract_json(_reply_text(r))
            if data is not None and all(k in data for k in required):
                return AIReply(data, p.name, model, round(time.time() - t0, 1))
            self.last_error = f"{key}: reply was not the expected JSON"
            return None
        return None

    def chat_json(self, system: str, user: str, max_tokens: int = 2000, required: tuple[str, ...] = ()) -> AIReply | None:
        if not self.enabled:
            self.last_error = "No AI key set"
            return None
        messages = [{"role": "system", "content": system + "\nReply with ONE JSON object only, no markdown."},
                    {"role": "user", "content": user}]
        for p in self.cfg.providers:
            for model in p.models:
                if self.cooldown.get(f"{p.name}:{model}", 0) > time.time():
                    continue
                reply = self._try(p, model, messages, max_tokens, required)
                if reply:
                    return reply
        return None
