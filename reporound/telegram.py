"""The small part of Telegram's bot interface that the weekly check needs. The token never appears in an error or a log."""
from __future__ import annotations

import json
import logging

import httpx

logging.getLogger("httpx").setLevel(logging.WARNING)  # httpx writes whole addresses, and the token is a part of them


class TelegramError(Exception):
    def __init__(self, text: str, code: int = 0, wait: int = 0):
        super().__init__(text)
        self.code, self.wait = code, wait

    @property
    def gone(self) -> bool:
        """This person blocked the bot or deleted the account."""
        return self.code == 403


class Telegram:
    def __init__(self, token: str, transport: httpx.BaseTransport | None = None):
        self.base = f"https://api.telegram.org/bot{token}/"
        self.transport = transport

    def call(self, method: str, data: dict | None = None, files: dict | None = None, timeout: float = 30) -> dict | list | bool:
        try:
            with httpx.Client(transport=self.transport, timeout=timeout) as c:
                r = c.post(self.base + method, data=data, files=files)
            reply = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise TelegramError(f"Telegram did not answer ({type(e).__name__})") from None  # "from None": the cause holds the address
        if not reply.get("ok"):
            wait = (reply.get("parameters") or {}).get("retry_after", 0)
            raise TelegramError(f"Telegram said: {reply.get('description', 'no')}", int(reply.get("error_code", 0)), int(wait))
        return reply["result"]

    def me(self) -> str:
        return self.call("getMe")["username"]

    def updates(self, offset: int, wait: int = 25) -> list[dict]:
        return self.call("getUpdates", {"offset": offset, "timeout": wait, "allowed_updates": json.dumps(["message", "callback_query"])},
                         timeout=wait + 15)

    def send(self, chat: int, text: str, buttons: list[list[tuple[str, str]]] | None = None) -> None:
        """text is Telegram's small HTML. buttons: rows of (words on it, what comes back)."""
        data = {"chat_id": chat, "text": text[:4000], "parse_mode": "HTML", "disable_web_page_preview": "true"}
        if buttons:
            data["reply_markup"] = json.dumps({"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in buttons]})
        self.call("sendMessage", data)

    def send_pdf(self, chat: int, name: str, content: bytes) -> None:
        self.call("sendDocument", {"chat_id": chat}, files={"document": (name, content, "application/pdf")}, timeout=90)

    def answer_button(self, callback_id: str) -> None:
        self.call("answerCallbackQuery", {"callback_query_id": callback_id})
