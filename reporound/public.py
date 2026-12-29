"""Everything that is different when RepoRound runs online for strangers (REPOROUND_PUBLIC=1).

On your own computer there is one person: you. Online, each visitor gets an anonymous number in a cookie and sees only their
own list and their own interviews. The free AI keys are shared, so each visitor gets a few AI reviews a day and the rest
of the review still works. A GitHub token on the server must never open a private repo for a stranger.
"""
from __future__ import annotations

import ipaddress
import os
import secrets
import threading
import time
from collections.abc import Mapping

COOKIE = "reporound_visitor"
YEAR = 31536000
QUEUE = 2  # reviews at the same moment on a small free server


def is_public() -> bool:
    return os.environ.get("REPOROUND_PUBLIC", "") == "1"


def _env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def profile_limit() -> int:
    """How many repos of one person the online version reviews in one go (they are read one after the other)."""
    return max(1, _env("REPOROUND_PROFILE_LIMIT", 15))


def _ip(text: str | None) -> str:
    try:
        return str(ipaddress.ip_address((text or "").strip()))
    except ValueError:
        return ""


def client_ip(headers: Mapping[str, str], peer: str | None) -> str:
    """The visitor's address. The first X-Forwarded-For value is whatever the caller typed, so it is never used. Render sits
    behind Cloudflare, which sets these two headers itself. Anywhere else only the address of the connection counts."""
    if os.environ.get("RENDER", "").lower() == "true" or os.environ.get("REPOROUND_TRUST_PROXY") == "1":
        last = headers.get("x-forwarded-for", "").split(",")[-1]
        return _ip(headers.get("true-client-ip")) or _ip(headers.get("cf-connecting-ip")) or _ip(last) or peer or "?"
    return peer or "?"


def visitor_of(cookies: Mapping[str, str]) -> tuple[str, bool]:
    """(number of this visitor, is it new). Only numbers of our own shape are accepted."""
    v = cookies.get(COOKIE, "")
    if len(v) == 32 and all(c in "0123456789abcdef" for c in v):
        return v, False
    return secrets.token_hex(16), True


class DailyBudget:
    """So many AI jobs a day for one address, and for everybody together."""

    def __init__(self, each: int, everybody: int, clock=time.time):
        self.each, self.everybody, self.clock = each, everybody, clock
        self.day, self.used, self.total = -1, {}, 0
        self.lock = threading.Lock()

    def take(self, who: str) -> bool:
        with self.lock:
            today = int(self.clock() // 86400)
            if today != self.day:
                self.day, self.used, self.total = today, {}, 0
            if self.used.get(who, 0) >= self.each or self.total >= self.everybody:
                return False
            self.used[who] = self.used.get(who, 0) + 1
            self.total += 1
            return True


def ai_budget() -> DailyBudget:
    return DailyBudget(_env("REPOROUND_AI_PER_VISITOR", 5), _env("REPOROUND_AI_PER_DAY", 80))


class Queue:
    """At most QUEUE reviews at once. The others wait, and their page says so."""

    def __init__(self, places: int = QUEUE):
        self.places = threading.Semaphore(places)

    def __enter__(self) -> None:
        self.places.acquire()

    def __exit__(self, *_: object) -> None:
        self.places.release()
