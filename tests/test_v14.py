"""1.4: fix plan by time, simple words, with a friend, before and after, PDF, and the weekly check on Telegram."""
import json
import re
import shutil
import time
from concurrent.futures import Future
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from reporound import cli, service
from reporound.bot import Bot
from reporound.pdf import clean, labels, review_pdf, weekly_pdf
from reporound.people import People
from reporound.plan import MINUTES, fix_plan, plan_markdown, score_without
from reporound.rules import JS_RULES, RUFF_SEVERITY
from reporound.simple import CODES, WORDS, explain, group
from reporound.telegram import Telegram, TelegramError
from reporound.web import create_app
from reporound.weekly import WORDS as WEEKLY_WORDS
from reporound.weekly import check_person, last_monday, message
from tests.conftest import BAD, GOOD, write
from tests.test_web import wait

IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture
def bad(app_noai, bad_repo):
    return app_noai.review_local(str(bad_repo))


# ------------------------------------------------------------------ plan
def test_plan_counts_like_the_review(app_noai, bad_repo, good_repo):
    for folder in (bad_repo, good_repo):
        d = app_noai.review_local(str(folder))["data"]
        assert score_without(d, set()) == d["score"]
        assert score_without(d, set(range(len(d["findings"])))) == 100


def test_plan_promise_is_true(app_noai, bad_repo):
    """The plan says what one repair gives. Do it for real and look."""
    d = app_noai.review_local(str(bad_repo))["data"]
    n = next(i for i, f in enumerate(d["findings"]) if f["id"] == "no-license")
    (bad_repo / "LICENSE").write_text("MIT License\n")
    assert app_noai.review_local(str(bad_repo))["score"] == score_without(d, {n})


def test_plan_fits_the_time_and_leaks_come_first(bad):
    p = fix_plan(bad["data"])
    assert {s["id"] for s in p["steps"][:2]} == {"secrets", "env-committed"}
    assert "cancel the leaked key" in p["alert"]
    for b in p["budgets"]:
        assert b["minutes"] <= b["budget"] and b["score"] >= p["score"]
    assert [b["score"] for b in p["budgets"]] == sorted(b["score"] for b in p["budgets"])
    assert sorted(s["n"] for s in p["steps"]) == list(range(len(bad["data"]["findings"])))
    assert p["alert"] in plan_markdown("local/bad", p)


def test_showcase_plan_keeps_the_cap(tmp_path, app_noai):
    d = app_noai.review_local(str(write(tmp_path / "show", {"README.md": GOOD["README.md"]})))["data"]
    assert d["score"] == score_without(d, set()) <= 69


def test_nothing_to_fix(bad):
    d = {**bad["data"], "findings": [], "score": 100}
    assert fix_plan(d)["steps"] == [] and "Nothing to fix" in plan_markdown("a/b", fix_plan(d))


def test_an_alphabet_is_not_a_leaked_key(tmp_path, app_noai):
    sample = "712345678" + ":AA" + "abcdefghijklmnopqrstuvwxyz1234567"
    real = "712345678" + ":AA" + "HdqTcvCHr1vGWJxfSeofSAs0K5PAuDsaw"
    for token, found in ((sample, False), (real, True)):
        d = app_noai.review_local(str(write(tmp_path / str(found), {**GOOD, "bot.py": f'T = "{token}"\n'})))["data"]
        assert any(f["id"] == "secrets" for f in d["findings"]) == found


# ------------------------------------------------------------------ simple words
def test_every_rule_has_words_in_every_language():
    ids = {f"ruff-{c}" for c in RUFF_SEVERITY} | {r[0] for r in JS_RULES}
    source = Path(service.__file__).with_name("review.py").read_text(encoding="utf-8")
    ids |= set(re.findall(r'add\("([a-z-]+)"', source)) | {"no-code"}
    for i in ids:
        assert group(i) in WORDS, i
        assert len({explain(i, lang) for lang in CODES}) == 4, i
    assert set(MINUTES) == set(WORDS)


def test_each_language_uses_its_own_letters():
    blocks = {"te": (0x0C00, 0x0C7F), "hi": (0x0900, 0x097F), "ta": (0x0B80, 0x0BFF)}
    for key, w in WORDS.items():
        for code, text in w.items():
            for other, (a, b) in blocks.items():
                assert any(a <= ord(c) <= b for c in text) == (other == code), (key, code, other)


# ------------------------------------------------------------------ pdf
@pytest.mark.parametrize("language", list(CODES))
def test_pdf_has_every_letter(bad, language):
    from fontTools.ttLib import TTFont

    from reporound.pdf import FONTS
    name = "latin" if language == "English" else CODES[language]
    for weight in ("400", "700"):
        known = TTFont(FONTS / f"{name}-{weight}.ttf").getBestCmap()
        text = "".join(w[CODES[language]] for w in WORDS.values()) + "".join(labels(language).values()) + "".join(WEEKLY_WORDS[language].values())
        assert not {c for c in clean(text) if ord(c) not in known}
    out = review_pdf(bad, fix_plan(bad["data"], language), language)
    assert out.startswith(b"%PDF") and len(out) > 8000


def test_pdf_survives_strange_text(bad):
    d = json.loads(json.dumps(bad))
    d["data"]["repo"] = "someone/" + "very-long-name-" * 6
    d["data"]["findings"][0]["title"] = "🔥 中文 → × " + "x" * 400
    assert review_pdf(d, fix_plan(d["data"])).startswith(b"%PDF")


# ------------------------------------------------------------------ a small GitHub
@pytest.fixture
def hub(app_noai, tmp_path, monkeypatch):
    """Two people with repos. hub["me/weak"] is a folder a test may change."""
    folders = {"me/weak": write(tmp_path / "w", BAD), "me/good": write(tmp_path / "g", GOOD), "pal/site": write(tmp_path / "s", GOOD)}

    def info(full):
        owner, name = full.split("/")
        return {"owner": {"login": owner}, "name": name, "description": "d", "topics": ["x"], "pushed_at": "2026-12-30T00:00:00Z"}

    def github(req):
        parts = req.url.path.strip("/").split("/")
        if parts[0] == "users":
            return httpx.Response(200, json=[info(f) for f in folders if f.startswith(parts[1] + "/")])
        full = "/".join(parts[1:3])
        return httpx.Response(200, json=info(full)) if full in folders else httpx.Response(404, json={})

    def download(owner, name, to, *_):
        shutil.copytree(folders[f"{owner}/{name}"], to)
        return to
    app_noai.http_client = httpx.Client(transport=httpx.MockTransport(github), base_url="https://api.github.com")
    monkeypatch.setattr(service, "download", download)
    return folders


# ------------------------------------------------------------------ with a friend
def test_two_people(app_noai, hub, monkeypatch):
    monkeypatch.delenv("REPOROUND_PUBLIC", raising=False)
    web = TestClient(create_app(app_noai))
    j = wait(web, web.post("/api/friend", json={"you": "me", "friend": "github.com/pal", "language": "Telugu"}).json()["job"])
    c = j["friend"]
    assert j["status"] == "done" and j["done"] == 3
    assert c["you"]["repos"] == 2 and c["friend"]["score"] > c["you"]["score"]
    tests = next(x for x in c["learn"] if x["id"] == "no-tests")
    assert tests["you"] == 50 and tests["friend"] == 100 and tests["start"]["repo"] == "me/weak" and "Tests" in tests["simple"]
    assert not c["teach"]


def test_two_repos_and_mistakes(app_noai, hub, monkeypatch):
    monkeypatch.delenv("REPOROUND_PUBLIC", raising=False)
    web = TestClient(create_app(app_noai))
    c = wait(web, web.post("/api/friend", json={"you": "me/good", "friend": "me/weak"}).json()["job"])["friend"]
    assert not c["learn"] and "secrets" in {x["id"] for x in c["teach"]}
    for you, friend in (("me", "pal/site"), ("me", "ME"), ("a b", "pal")):
        assert web.post("/api/friend", json={"you": you, "friend": friend}).status_code == 400
    j = wait(web, web.post("/api/friend", json={"you": "me", "friend": "nobody"}).json()["job"])
    assert j["status"] == "error" and "nobody" in j["error"]


def test_friend_in_the_terminal(app_noai, hub, capsys, monkeypatch):
    monkeypatch.setattr(service, "App", lambda: app_noai)
    assert cli.main(["friend", "me", "pal"]) == 0
    assert "You can learn" in capsys.readouterr().out


# ------------------------------------------------------------------ before and after
def test_journey_goes_back_to_the_first_review(app_noai, bad_repo, monkeypatch):
    monkeypatch.delenv("REPOROUND_PUBLIC", raising=False)
    web = TestClient(create_app(app_noai))
    first = app_noai.review_local(str(bad_repo))
    assert web.get(f"/api/reviews/{first['id']}/journey").json() == {"first": True}
    for name in ("LICENSE", ".gitignore"):
        (bad_repo / name).write_text("MIT License\n")
        last = app_noai.review_local(str(bad_repo))
    c = web.get(f"/api/reviews/{last['id']}/journey").json()
    assert c["from_id"] == first["id"] and {f["id"] for f in c["fixed"]} == {"no-license", "no-gitignore"} and not c["new_rules"]
    assert set(c["proud"]) == {"A licence", "A .gitignore"}
    assert web.get(f"/api/reviews/{last['id']}/report.pdf?language=Tamil").content.startswith(b"%PDF")
    assert web.get(f"/api/reviews/{last['id']}/plan?language=Hindi").json()["steps"][0]["simple"]
    assert web.get("/api/reviews/none/plan").status_code == 404


def test_the_public_card_never_tells_about_a_leak(app_noai, bad_repo):
    from reporound.friend import proud
    fixed = app_noai.review_local(str(bad_repo))["data"]["findings"]
    shown = " ".join(proud(fixed)).lower()
    assert "leak" not in shown and "secret" not in shown and ".env file" not in shown and "automated tests" in shown


# ------------------------------------------------------------------ the weekly check
class FakeTelegram:
    def __init__(self):
        self.sent, self.files, self.fail = [], [], None

    def __call__(self, req):
        method = req.url.path.split("/")[-1]
        if self.fail and method.startswith("send"):
            return httpx.Response(self.fail, json={"ok": False, "error_code": self.fail, "description": "no"})
        if method == "sendMessage":
            self.sent.append(dict(httpx.QueryParams(req.content.decode())))
        if method == "sendDocument":
            self.files.append(req.content)
        return httpx.Response(200, json={"ok": True, "result": {"username": "rr_bot"}})


class Now:
    """A worker that does the job at once."""

    def submit(self, fn, *args):
        fn(*args)
        return Future()


@pytest.fixture
def world(app_noai, hub, tmp_path):
    fake = FakeTelegram()
    bot = Bot(app_noai, People(tmp_path / "w.db"), Telegram("123:SECRET", httpx.MockTransport(fake)), worker=Now())
    bot.name = "rr_bot"
    return bot, fake, hub


def says(bot, chat, text, kind="private"):
    bot.handle({"message": {"chat": {"id": chat, "type": kind}, "text": text}})


def test_only_the_first_link_makes_an_owner(world):
    bot, fake, _ = world
    says(bot, 5, "/start")
    says(bot, 5, "/check")
    assert not bot.people.all() and "private" in fake.sent[-1]["text"]
    says(bot, 1, f"/start {bot.claim}")
    says(bot, 2, f"/start {bot.claim}")
    assert [p["chat"] for p in bot.people.all()] == [1]
    says(bot, 1, "/me me")
    assert bot.people.owner()["github"] == "me"


def test_invite_is_for_one_person(world):
    bot, fake, _ = world
    says(bot, 1, f"/start {bot.claim}")
    says(bot, 1, "/add pal")
    code = fake.sent[-1]["text"].split("start=")[1]
    says(bot, 2, f"/start {code}")
    says(bot, 3, f"/start {code}")
    assert [p["chat"] for p in bot.people.all()] == [1, 2]
    says(bot, 2, "/add friend")  # not the owner
    assert "for one person" not in fake.sent[-1]["text"] and "start=" not in fake.sent[-1]["text"]
    says(bot, 2, "/stop")
    assert bot.people.get(2)
    says(bot, 2, "/stop yes")
    assert not bot.people.get(2) and not bot.people.weeks(2, "9999")
    says(bot, 1, "/add pal")
    says(bot, 1, "/remove pal")
    says(bot, 4, f"/start {fake.sent[-2]['text'].split('start=')[1]}")
    assert not bot.people.get(4)
    says(bot, 1, "/start x", kind="group")


def test_old_invite_is_refused(world):
    bot, _, _ = world
    code = bot.people.invite("pal")
    bot.people._do("UPDATE invites SET made=?", time.time() - 8 * 86400)
    assert bot.people.use_invite(code) == ""


def test_reports_and_progress(world):
    bot, fake, hub = world
    says(bot, 1, f"/start {bot.claim}")
    says(bot, 1, "/me me")
    says(bot, 1, "/language Telugu")
    says(bot, 1, "/check")
    first = fake.sent[-1]["text"]
    assert "మీ మొదటి check" in first and "secret key" in first and len(fake.files) == 1 and b"%PDF" in fake.files[0]
    # one week later the key is gone and a licence is there
    bot.people._do("UPDATE weeks SET week='2026-01-05'")
    bot.people._do("UPDATE people SET week='2026-01-05'")
    (hub["me/weak"] / ".env").unlink()
    (hub["me/weak"] / "LICENSE").write_text("MIT License\n")
    says(bot, 1, "/language English")
    says(bot, 1, "/check")
    second = fake.sent[-1]["text"]
    assert "up " in second and "weak: No LICENSE" in second and "Repaired since last week" in second


def test_a_member_cannot_ask_all_the_time(world):
    bot, fake, _ = world
    bot.people.join(2, "pal")
    says(bot, 2, "/check")
    n = len(fake.files)
    says(bot, 2, "/check")
    assert len(fake.files) == n == 1 and "short time ago" in fake.sent[-1]["text"]


def test_monday_and_a_computer_that_was_off(world):
    bot, _, _ = world
    bot.people.join(1, "me", owner=True)
    at = lambda d, h: datetime(2027, 1, d, h, tzinfo=IST)  # noqa: E731 - 4 January 2027 is a Monday
    assert last_monday(at(4, 8)).day == 28 and last_monday(at(4, 9)).day == 4 and last_monday(at(10, 23)).day == 4
    assert bot.due(at(4, 9)) == [1] and bot.due(at(6, 20)) == [1]
    assert bot.due(at(8, 9)) == []  # Friday: too late, it waits for the next Monday
    bot.people.save_week(1, "2027-01-04", {"average": 50, "version": "1", "repos": [], "fixed": []})
    assert bot.due(at(4, 10)) == [] and bot.due(at(11, 9)) == [1]


def test_trouble_with_telegram_and_github(world, capsys):
    bot, fake, _ = world
    bot.people.join(1, "nobody", owner=True)
    bot._queue(1)  # a person without repos
    assert bot.failed[1][0] == 1 and 1 not in bot.busy
    bot.people.join(2, "pal")
    fake.fail = 500
    bot._queue(2)
    assert bot.people.get(2)["week"] == ""  # not sent, so not marked as sent
    fake.fail = 403
    bot._queue(2)
    assert not bot.people.get(2)  # he blocked the bot
    assert "SECRET" not in capsys.readouterr().err


def test_the_token_never_shows(caplog):
    def broken(req):
        raise httpx.ConnectError(f"no way to {req.url}")
    with pytest.raises(TelegramError) as e:
        Telegram("123:SECRET", httpx.MockTransport(broken)).me()
    assert "SECRET" not in str(e.value) and e.value.__suppress_context__ and "SECRET" not in caplog.text


def test_message_is_safe_html(app_noai, hub):
    r = check_person(app_noai, "me", "English", [], "4 Jan 2027")
    r["top"][0]["title"] = "<script> & co"
    assert "<script>" not in message(r, "English") and "&lt;script&gt;" in message(r, "English")
    assert weekly_pdf({**r, "weeks": [40, 55, 52, 70]}, "Hindi").startswith(b"%PDF")


def test_preview_needs_no_telegram(app_noai, hub, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(service, "App", lambda: app_noai)
    monkeypatch.delenv("REPOROUND_TELEGRAM_TOKEN", raising=False)
    assert cli.main(["weekly", "--preview", "me", "--pdf", str(tmp_path / "w.pdf")]) == 0
    assert (tmp_path / "w.pdf").read_bytes().startswith(b"%PDF") and "<b>" not in capsys.readouterr().out
    assert cli.main(["weekly"]) == 2


def test_plan_for_claude(bad, app_noai):
    from reporound import mcp_server
    mcp_server.use_app(app_noai)
    try:
        out = mcp_server.get_fix_plan(bad["id"], 15)
        assert out["minutes"] <= 15 and out["score_after"] > out["score_now"]
    finally:
        mcp_server.use_app(None)



@pytest.mark.parametrize("language", ["Telugu", "Hindi", "Tamil"])
def test_letters_join_also_after_an_english_word(language):
    """A line that starts with LICENSE was once taken for English, and the letters after it stood on top of each other."""
    from reporound.pdf import Paper
    p = Paper(language, "").p
    p.set_font("text", size=10)
    words = explain("no-license", language).split(" ", 1)[1]
    assert p.get_string_width("LICENSE " + words) == pytest.approx(p.get_string_width("LICENSE ") + p.get_string_width(words), abs=.3)


def test_a_published_copy_is_not_copy_and_paste(tmp_path):
    from reporound.review import duplicates
    from reporound.scan import scan
    code = "\n".join(f"export const value{i} = compute({i}) + offset({i});" for i in range(20))
    write(tmp_path, {"app/web/table.js": code, "docs/table.js": code})
    assert duplicates(scan(tmp_path)) == []
    write(tmp_path, {"app/web/other.js": code})
    assert len(duplicates(scan(tmp_path))) == 1


def test_a_pretend_password_in_a_test_is_fine(tmp_path, app_noai):
    body = 'def sign_in(name="asha", password="open-sesame-9"):\n    return name, password\n'
    for where, found in (("tests/conftest.py", False), ("app/login.py", True)):
        d = app_noai.review_local(str(write(tmp_path / str(found), {**GOOD, where: body})))["data"]
        assert ("S107" in json.dumps(d["findings"])) == found
