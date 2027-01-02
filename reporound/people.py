"""Who gets the weekly check, and what it found each week. One small SQLite file, next to the reviews."""
from __future__ import annotations

import json
import secrets
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (chat INTEGER PRIMARY KEY, github TEXT NOT NULL, language TEXT NOT NULL, owner INTEGER NOT NULL,
                                   week TEXT NOT NULL, checked REAL NOT NULL);
CREATE TABLE IF NOT EXISTS invites (code TEXT PRIMARY KEY, github TEXT NOT NULL, made REAL NOT NULL);
CREATE TABLE IF NOT EXISTS weeks (chat INTEGER NOT NULL, week TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (chat, week));
"""
INVITE_DAYS = 7


class People:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.executescript(SCHEMA)

    def _rows(self, sql: str, *args) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def _do(self, sql: str, *args) -> int:
        with self.lock, self.db:
            return self.db.execute(sql, args).rowcount

    # ---- people
    def all(self) -> list[dict]:
        return self._rows("SELECT * FROM people ORDER BY owner DESC, github")

    def get(self, chat: int) -> dict | None:
        return next(iter(self._rows("SELECT * FROM people WHERE chat=?", chat)), None)

    def owner(self) -> dict | None:
        return next(iter(self._rows("SELECT * FROM people WHERE owner=1")), None)

    def join(self, chat: int, github: str, owner: bool = False, language: str = "English") -> None:
        before = self.get(chat)
        if before and before["github"].lower() != github.lower():
            self._do("DELETE FROM weeks WHERE chat=?", chat)  # the old weeks belong to another GitHub name
        self._do("INSERT INTO people VALUES (?,?,?,?,'',0) ON CONFLICT(chat) DO UPDATE SET github=excluded.github, week=''",
                 chat, github, language, int(owner))

    def set_language(self, chat: int, language: str) -> None:
        self._do("UPDATE people SET language=? WHERE chat=?", language, chat)

    def leave(self, chat: int) -> None:
        """Everything about this person goes, also the old weeks."""
        self._do("DELETE FROM weeks WHERE chat=?", chat)
        self._do("DELETE FROM people WHERE chat=?", chat)

    # ---- invitations: one link for one person
    def invite(self, github: str) -> str:
        code = secrets.token_urlsafe(12)
        self._do("DELETE FROM invites WHERE lower(github)=lower(?)", github)
        self._do("INSERT INTO invites VALUES (?,?,?)", code, github, time.time())
        return code

    def use_invite(self, code: str) -> str:
        """The GitHub name behind the link, once. Empty when the link is old, used or wrong."""
        found = self._rows("SELECT github FROM invites WHERE code=? AND made>?", code, time.time() - INVITE_DAYS * 86400)
        return found[0]["github"] if found and self._do("DELETE FROM invites WHERE code=?", code) else ""

    def uninvite(self, github: str) -> int:
        return self._do("DELETE FROM invites WHERE lower(github)=lower(?)", github)

    # ---- weeks
    def save_week(self, chat: int, week: str, data: dict) -> None:
        self._do("INSERT OR REPLACE INTO weeks VALUES (?,?,?)", chat, week, json.dumps(data))
        self._do("UPDATE people SET week=?, checked=? WHERE chat=?", week, time.time(), chat)

    def weeks(self, chat: int, before: str, limit: int = 12) -> list[dict]:
        """Oldest first."""
        rows = self._rows("SELECT data FROM weeks WHERE chat=? AND week<? ORDER BY week DESC LIMIT ?", chat, before, limit)
        return [json.loads(r["data"]) for r in reversed(rows)]
