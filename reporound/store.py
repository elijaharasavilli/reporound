"""Saves reviews and interviews in a small SQLite file (data/reporound.db), so you can see your progress."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS reviews (id TEXT PRIMARY KEY, repo TEXT NOT NULL, created REAL NOT NULL, score INTEGER NOT NULL,
                                    data TEXT NOT NULL, digest TEXT NOT NULL, stack TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS reviews_repo ON reviews(repo, created);
CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, created REAL NOT NULL, status TEXT NOT NULL, data TEXT NOT NULL);
"""


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.executescript(SCHEMA)

    # ---- reviews
    def save_review(self, rid: str, repo: str, score: int, data: dict, digest: str, stack: list[str]) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO reviews VALUES (?,?,?,?,?,?,?)",
                            (rid, repo, time.time(), score, json.dumps(data), digest, json.dumps(stack)))

    def review(self, rid: str) -> dict | None:
        with self.lock:
            r = self.db.execute("SELECT * FROM reviews WHERE id=?", (rid,)).fetchone()
        return self._review_row(r) if r else None

    def latest_review(self, repo: str) -> dict | None:
        with self.lock:
            r = self.db.execute("SELECT * FROM reviews WHERE lower(repo)=lower(?) ORDER BY created DESC LIMIT 1", (repo,)).fetchone()
        return self._review_row(r) if r else None

    def previous_review(self, r: dict) -> dict | None:
        """The review of the same repo just before this one (to compare against)."""
        with self.lock:
            row = self.db.execute("SELECT * FROM reviews WHERE lower(repo)=lower(?) AND created < ? AND id != ? "
                                  "ORDER BY created DESC LIMIT 1", (r["repo"], r["created"], r["id"])).fetchone()
        return self._review_row(row) if row else None

    def reviews(self, limit: int = 100) -> list[dict]:
        """Latest review per repo, plus that repo's score history (oldest → newest)."""
        with self.lock:
            rows = self.db.execute("SELECT id, repo, created, score FROM reviews ORDER BY created").fetchall()
        by: dict[str, dict] = {}
        for r in rows:
            d = by.setdefault(r["repo"].lower(), {"repo": r["repo"], "history": []})
            d["history"].append({"score": r["score"], "created": r["created"]})
            d.update({"id": r["id"], "score": r["score"], "created": r["created"]})
        return sorted(by.values(), key=lambda d: -d["created"])[:limit]

    @staticmethod
    def _review_row(r: sqlite3.Row) -> dict:
        return {"id": r["id"], "repo": r["repo"], "created": r["created"], "score": r["score"], "data": json.loads(r["data"]),
                "digest": r["digest"], "stack": json.loads(r["stack"])}

    # ---- sessions
    def save_session(self, s: dict) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,?,?)", (s["id"], s["created"], s["status"], json.dumps(s)))

    def session(self, sid: str) -> dict | None:
        with self.lock:
            r = self.db.execute("SELECT data FROM sessions WHERE id=?", (sid,)).fetchone()
        return json.loads(r["data"]) if r else None

    def sessions(self, limit: int = 50) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT data FROM sessions ORDER BY created DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            s = json.loads(r["data"])
            rep = s.get("report") or {}
            out.append({"id": s["id"], "created": s["created"], "repos": s["repos"], "round": s.get("round_label", s["round"]),
                        "status": s["status"], "overall": rep.get("overall"), "verdict": rep.get("verdict"),
                        "questions": len(s["questions"]), "answered": sum(1 for q in s["questions"] if q.get("eval"))})
        return out

    def delete_session(self, sid: str) -> None:
        with self.lock, self.db:
            self.db.execute("DELETE FROM sessions WHERE id=?", (sid,))
