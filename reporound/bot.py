"""The Telegram bot of the weekly check. Start it with `reporound weekly` on a computer or server that stays on.

The first start prints a link. Whoever opens it becomes the owner, once. The owner lets other people in with /add, which gives a
link for exactly one person. Everybody else gets a friendly no. /stop deletes everything about a person.
"""
from __future__ import annotations

import secrets
import sys
import time
from concurrent.futures import Executor, ThreadPoolExecutor
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

from .github import GitHubError, parse_user
from .people import People
from .pdf import available, weekly_pdf
from .service import App
from .simple import CODES, NATIVE
from .telegram import Telegram, TelegramError
from .weekly import check_person, last_monday, message

AGAIN = 6 * 3600  # a person may ask for an extra check every 6 hours
RETRY = 3600
TRIES = 3
HELP = ("I look at your public GitHub repos every Monday and send you a short report.\n\n/check  look now\n/language  English, తెలుగు, हिन्दी, தமிழ்\n"
        "/stop  no more reports, and delete my data")
HELP_OWNER = "\n\nOnly for you:\n/me name  your own GitHub name\n/add name  a link for one person\n/remove name\n/list"


class Bot:
    def __init__(self, app: App, people: People, tg: Telegram, zone: str = "Asia/Kolkata", worker: Executor | None = None):
        self.app, self.people, self.tg, self.zone = app, people, tg, ZoneInfo(zone)
        self.worker = worker or ThreadPoolExecutor(1)  # checks take minutes, the bot must go on listening
        self.claim = secrets.token_urlsafe(12)
        self.name = ""
        self.busy: set[int] = set()
        self.failed: dict[int, tuple[int, float]] = {}  # chat: how often, and when to try again

    # ---------------------------------------------------------------- what people write
    def handle(self, update: dict) -> None:
        button = update.get("callback_query")
        msg = (button or update).get("message") or {}
        chat = msg.get("chat") or {}
        if chat.get("type") != "private":
            return  # never in groups: a report is for one person
        if button:
            self.tg.answer_button(button["id"])
        text = button["data"] if button else msg.get("text") or ""
        command, _, rest = text.strip().partition(" ")
        self._command(chat["id"], command.split("@")[0].lower(), rest.strip())

    def _command(self, chat: int, command: str, rest: str) -> None:
        person = self.people.get(chat)
        if command == "/start" and rest and self._let_in(chat, rest):
            return
        if not person:
            self.tg.send(chat, "This check is private for now. Ask the person who told you about it for your own link.")
            return
        mine = {"/check": self._check, "/language": self._language, "/stop": self._stop}
        owners = {"/me": self._me, "/add": self._add, "/remove": self._remove, "/list": self._list}
        do = mine.get(command) or (owners.get(command) if person["owner"] else None)
        if do:
            do(person, rest)
        else:
            self.tg.send(chat, HELP + (HELP_OWNER if person["owner"] else ""))

    def _let_in(self, chat: int, code: str) -> bool:
        if not self.people.owner() and secrets.compare_digest(code.encode(), self.claim.encode()):
            self.people.join(chat, "", owner=True)
            self.tg.send(chat, "You are the owner now. Write /me and your GitHub name, for example /me octocat")
            return True
        name = self.people.use_invite(code)
        if not name:
            return False
        self.people.join(chat, name, owner=bool((self.people.get(chat) or {}).get("owner")))
        self.tg.send(chat, f"Welcome! I will look at github.com/{escape(name)} every Monday. Only public repos, and I never run the code.\n\n{HELP}")
        self._language(self.people.get(chat), "")
        return True

    def _language(self, person: dict, rest: str) -> None:
        if rest in CODES:
            self.people.set_language(person["chat"], rest)
            self.tg.send(person["chat"], f"{NATIVE[rest]} ✓", [[("Check now", "/check")]])
        else:
            self.tg.send(person["chat"], "Choose your language:", [[(NATIVE[x], f"/language {x}") for x in CODES]])

    def _stop(self, person: dict, rest: str) -> None:
        if rest != "yes":
            self.tg.send(person["chat"], "Stop the reports and delete everything about you here?", [[("Yes, delete", "/stop yes"), ("No", "/help")]])
            return
        self.people.leave(person["chat"])
        self.tg.send(person["chat"], "Done. Everything is deleted. All the best for your projects!")

    def _name(self, chat: int, text: str) -> str:
        try:
            return parse_user(text)
        except GitHubError:
            self.tg.send(chat, "Write it with the GitHub name, for example /add octocat")
            return ""

    def _me(self, person: dict, rest: str) -> None:
        name = self._name(person["chat"], rest)
        if name:
            self.people.join(person["chat"], name)
            self._language(self.people.get(person["chat"]), "")

    def _add(self, person: dict, rest: str) -> None:
        name = self._name(person["chat"], rest)
        if name:
            self.tg.send(person["chat"], f"Send this link to {escape(name)}. It works once, for 7 days:\nhttps://t.me/{self.name}?start={self.people.invite(name)}")

    def _remove(self, person: dict, rest: str) -> None:
        gone = [p for p in self.people.all() if p["github"].lower() == rest.lower() and not p["owner"]]
        for p in gone:
            self.people.leave(p["chat"])
        links = self.people.uninvite(rest)
        self.tg.send(person["chat"], "Removed." if gone or links else "I don't know this name. See /list")

    def _list(self, person: dict, rest: str) -> None:
        rows = [f"{escape(p['github'] or '(no name yet)')}, {p['language']}, last report {p['week'] or 'none'}" for p in self.people.all()]
        self.tg.send(person["chat"], "\n".join(rows))

    def _check(self, person: dict, rest: str) -> None:
        chat = person["chat"]
        if not person["github"]:
            self.tg.send(chat, "First tell me your GitHub name: /me name")
        elif chat in self.busy:
            self.tg.send(chat, "I am already looking. It takes a few minutes.")
        elif not person["owner"] and time.time() - person["checked"] < AGAIN:
            self.tg.send(chat, "I looked only a short time ago. Repair something first, and ask again in a few hours.")
        else:
            self.tg.send(chat, "I am looking at your repos now. It takes a few minutes.")
            self._queue(chat)

    # ---------------------------------------------------------------- the reports
    def _queue(self, chat: int) -> None:
        self.busy.add(chat)
        self.worker.submit(self._report, chat)

    def _report(self, chat: int) -> None:
        try:
            self._make_and_send(chat)
            self.failed.pop(chat, None)
        except TelegramError as e:
            if e.gone:
                self.people.leave(chat)
            else:
                self._failed(chat, e)
        except Exception as e:  # noqa: BLE001 - one broken report must not stop the bot for everybody
            self._failed(chat, e)
        finally:
            self.busy.discard(chat)

    def _make_and_send(self, chat: int) -> None:
        person = self.people.get(chat)
        if not person:
            return  # he wrote /stop while he was waiting
        now = datetime.now(self.zone)
        week = last_monday(now).date().isoformat()
        report = check_person(self.app, person["github"], person["language"], self.people.weeks(chat, week), now.strftime("%d %b %Y").lstrip("0"))
        if not self.people.get(chat):
            return
        self.tg.send(chat, message(report, person["language"]), [[("Check again", "/check"), ("Language", "/language")]])
        self.people.save_week(chat, week, {k: report[k] for k in ("average", "version", "repos", "fixed")})
        if available():
            self.tg.send_pdf(chat, f"reporound-{person['github']}-{week}.pdf", weekly_pdf(report, person["language"]))

    def _failed(self, chat: int, e: Exception) -> None:
        times = self.failed.get(chat, (0, 0.0))[0] + 1
        self.failed[chat] = (times, time.time() + max(RETRY, getattr(e, "wait", 0)))
        print(f"  A report failed ({type(e).__name__}), try {times} of {TRIES}", file=sys.stderr)
        if times == TRIES:
            try:
                self.tg.send(chat, "I could not read your repos this week. I will try again next Monday, or write /check.")
            except TelegramError as again:
                print(f"  {again}", file=sys.stderr)

    def due(self, now: datetime | None = None) -> list[int]:
        """Who should get the report of this week now. A computer that was off on Monday catches up until Thursday."""
        now = now or datetime.now(self.zone)
        monday = last_monday(now)
        if (now - monday).days >= 3:
            return []
        week, out = monday.date().isoformat(), []
        for p in self.people.all():
            times, again = self.failed.get(p["chat"], (0, 0.0))
            if p["github"] and p["week"] < week and p["chat"] not in self.busy and times < TRIES and time.time() >= again:
                out.append(p["chat"])
        return out

    def run(self) -> None:
        self.name = self.tg.me()
        print(f"\n  The weekly check is running as @{self.name}. Press Ctrl+C to stop.")
        if not self.people.owner():
            print(f"  Open this link on your phone to become the owner:\n  https://t.me/{self.name}?start={self.claim}\n")
        offset = 0
        while True:
            try:
                for u in self.tg.updates(offset):
                    offset = u["update_id"] + 1
                    self._safely(u)
            except TelegramError as e:
                print(f"  {e}", file=sys.stderr)
                time.sleep(max(5, e.wait))
            monday = last_monday(datetime.now(self.zone)).date().isoformat()
            if getattr(self, "_week", monday) != monday:
                self.failed.clear()  # a new week, new tries
            self._week = monday
            for chat in self.due():
                self._queue(chat)

    def _safely(self, update: dict) -> None:
        """An odd message, or a person who blocked the bot, must not stop it for the others."""
        try:
            self.handle(update)
        except (TelegramError, KeyError, TypeError) as e:
            print(f"  One message could not be answered ({type(e).__name__})", file=sys.stderr)
