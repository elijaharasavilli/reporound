"""Command line.

    reporound                         start the web app at http://127.0.0.1:8090 (opens your browser)
    reporound review owner/repo       review one repo in the terminal
    reporound review C:\\Projects\\aid  review a folder on your computer (before you push!)
    reporound profile username        review all your public repos and get a portfolio score
    reporound review owner/repo --md  print the fix checklist as Markdown (paste into a GitHub issue)
    reporound review owner/repo --fail-under 70    exit 1 if the score is below 70 (for CI)
    reporound review . --plan         what to fix first in 15 minutes, 1 hour or 3 hours
    reporound friend you your-friend  compare two GitHub names (or two repos)
    reporound weekly --preview you --pdf week.pdf   see your weekly report without Telegram
    reporound weekly                  the Telegram bot that sends it every Monday
    reporound review . --prompts      print a fix prompt per problem, for Claude Code / Cursor / Copilot
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from .github import GitHubError

C = {"high": "\033[91m", "medium": "\033[93m", "low": "\033[90m", "ok": "\033[92m", "b": "\033[1m", "x": "\033[0m", "lime": "\033[38;5;154m"}


def _color() -> bool:
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return False
    if os.name == "nt":
        os.system("")  # noqa: S605 S607 - fixed string, turns on ANSI colours in Windows terminals  # nosec B605
    return True


def paint(text: str, key: str, on: bool) -> str:
    return f"{C[key]}{text}{C['x']}" if on else text


def print_ai_points(ai: dict, on: bool) -> None:
    for x in ai.get("drawbacks", []):
        mark = {"real": " ✓ checked", "unsure": " ? not proven"}.get(x.get("check", ""), "")
        print("   • " + paint(f"[AI · {x['severity']}{mark}]", x["severity"], on) + f" {x['title']} ({x['file']})\n      Fix: {x['fix']}")
    if ai.get("dropped"):
        print(paint(f"   ({len(ai['dropped'])} AI point(s) removed: the code already handles them)", "low", on))


def print_review(r: dict, on: bool) -> None:
    d = r["data"]
    score_key = "ok" if d["score"] >= 70 else "medium" if d["score"] >= 50 else "high"
    print()
    print(paint(f"  {d['repo']}", "b", on) + "   " + paint(f"{d['score']}/100 ({d['grade']})", score_key, on)
          + (f"   was {d['previous_score']}" if d.get("previous_score") is not None else ""))
    for k, v in d["categories"].items():
        if v.get("skipped"):
            print(f"  {k:<18} {'·' * 10} n/a (no code)")
            continue
        filled = round(10 * v["score"] / v["max"])
        print(f"  {k:<18} {paint('█' * filled, 'lime', on)}{'░' * (10 - filled)} {v['score']:g}/{v['max']}")
    for s in d["strengths"]:
        print(paint("  ✓ ", "ok", on) + s)
    ai = d.get("ai") or {}
    if ai.get("verdict"):
        print("\n  " + paint("Interviewer's impression: ", "b", on) + ai["verdict"])
    print("\n" + paint("  Fix list", "b", on))
    for i, f in enumerate(d["findings"], 1):
        print(f"  {i:>2}. " + paint(f"[{f['severity']}]", f["severity"], on) + f" {f['title']}")
        print(f"      Fix: {f['fix']}")
        if f["where"]:
            print(paint(f"      at {', '.join(f['where'][:3])}", "low", on))
    print_ai_points(ai, on)
    if ai.get("interview_questions"):
        print("\n" + paint("  They will ask you:", "b", on))
        for q in ai["interview_questions"]:
            print(f"   ? {q}")
    print()


def print_changes(c: dict | None, on: bool) -> None:
    """After a review: what you fixed and what is new since the last review of the same repo."""
    if not c or (not c["fixed"] and not c["new"]):
        return
    print(paint(f"  Since the last review: {c['from_score']} → {c['to_score']}", "b", on))
    for f in c["fixed"]:
        print(paint("   ✓ fixed: ", "ok", on) + f["title"])
    for f in c["new"]:
        print(paint("   ✗ new:   ", "high", on) + f["title"])
    print()


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="reporound", description="Mock interviews about your own GitHub code, plus a Repo Review.")
    sub = p.add_subparsers(dest="cmd")
    w = sub.add_parser("web", help="start the web app (default)")
    w.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8090")))
    w.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    w.add_argument("--no-browser", action="store_true")
    r = sub.add_parser("review", help="review one repo (owner/repo, a GitHub link, or a local folder)")
    r.add_argument("target")
    r.add_argument("--no-ai", action="store_true", help="skip the AI code review")
    r.add_argument("--md", action="store_true", help="print Markdown instead")
    r.add_argument("--prompts", action="store_true", help="print a fix prompt for each problem (for a coding agent)")
    r.add_argument("--plan", action="store_true", help="print the fix plan by time")
    r.add_argument("--language", default="English")
    r.add_argument("--fail-under", type=int, default=0, help="exit with code 1 if the score is lower (CI gate)")
    pr = sub.add_parser("profile", help="review all public repos of a GitHub user")
    pr.add_argument("user")
    pr.add_argument("--limit", type=int, default=30)
    pr.add_argument("--no-ai", action="store_true")
    fr = sub.add_parser("friend", help="compare two GitHub names, or two repos")
    fr.add_argument("you")
    fr.add_argument("friend")
    wk = sub.add_parser("weekly", help="the Telegram bot of the weekly check (or --preview without Telegram)")
    wk.add_argument("--preview", metavar="GITHUB_NAME", help="print the report of this person now")
    wk.add_argument("--language", default="English", choices=["English", "Telugu", "Hindi", "Tamil"])
    wk.add_argument("--pdf", metavar="FILE", help="with --preview: also save the PDF")
    return p


def cmd_web(a: argparse.Namespace) -> int:
    import threading
    import webbrowser

    import uvicorn

    from .web import create_app
    port = getattr(a, "port", int(os.environ.get("PORT", "8090")))
    host = getattr(a, "host", os.environ.get("HOST", "127.0.0.1"))
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '::') else host}:{port}"  # noqa: S104 - display only
    print(f"\n  RepoRound is running at {url}\n  Press Ctrl+C to stop.\n")
    if not getattr(a, "no_browser", False) and not os.environ.get("REPOROUND_PUBLIC"):
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(), host=host, port=port, log_level="warning")
    return 0


def cmd_review(app, a: argparse.Namespace, on: bool) -> int:
    from .report_md import review_markdown
    if not a.no_ai and not app.ai.enabled:
        print("  (No AI key in .env, so this is the static review only. See START-HERE.md to add a free Gemini key.)")
    is_local = Path(a.target).expanduser().is_dir()
    r = app.review_local(a.target, not a.no_ai, a.language) if is_local else app.review_repo(a.target, not a.no_ai, a.language)
    saved = app.store.review(r["id"])
    if a.plan:
        from .plan import fix_plan, plan_markdown
        print(plan_markdown(r["repo"], fix_plan(saved["data"])), end="")
    elif a.prompts:
        from .prompts import prompts_markdown
        print(prompts_markdown(saved), end="")
    elif a.md:
        print(review_markdown(saved), end="")
    else:
        print_review(r, on)
        print_changes(app.compare_with_previous(r["id"]), on)
    if a.fail_under and r["score"] < a.fail_under:
        print(f"  Score {r['score']} is below --fail-under {a.fail_under}.")
        return 1
    return 0


def cmd_profile(app, a: argparse.Namespace, on: bool) -> int:
    from . import github
    repos = [x for x in github.list_repos(a.user, app.cfg.github_token) if not x.archived and not x.is_profile_page][: a.limit]
    print(f"\n  Reviewing {len(repos)} repos of {a.user}…")
    results = []
    for i, info in enumerate(repos):
        try:
            r = app.review_repo(info.full_name, not a.no_ai and i < 5, info=info)
        except GitHubError as e:
            print(f"   —      {info.name:<32} {e}")
            continue
        results.append(r)
        d = r["data"]
        print(f"  {d['score']:>3}/100 {d['grade']}  {info.name:<32} {sum(f['severity'] == 'high' for f in d['findings'])} high-priority issues")
    pf = app.portfolio(results)
    if pf:
        print(paint(f"\n  Portfolio score: {pf['average']}/100 across {pf['count']} repos", "b", on))
        print("  Pin these on your profile: " + (", ".join(x.split("/")[-1] for x in pf["pin"]) or "none yet, fix the urgent items first"))
        if pf["secrets"]:
            print(paint("  ⚠ Possible leaked secrets in: " + ", ".join(pf["secrets"]) + " (fix these today)", "high", on))
        for f in pf["fix_first"][:5]:
            print(f"   - {f['repo'].split('/')[-1]}: {f['title']}")
    print("\n  Open the web app (run `reporound`) for full details and the interview.\n")
    return 0


def cmd_friend(app, a: argparse.Namespace, on: bool) -> int:
    job = {"results": [], "done": 0}
    print("\n  Reading both sides, this takes a few minutes…")
    app._run_friend(job, {"you": a.you, "friend": a.friend, "repos": "/" in a.you.replace("https://github.com/", "").strip("/")})
    c = job["friend"]
    for side in (c["you"], c["friend"]):
        print(paint(f"  {side['name']:<32} {side['score']}/100", "b", on) + f"   best: {side['best']['repo'].split('/')[-1]} ({side['best']['score']})")
    for title, key in (("You can learn", "learn"), ("You can show", "teach"), ("Do it together", "together")):
        if c[key]:
            print("\n" + paint(f"  {title}", "b", on))
            for x in c[key]:
                print(f"   - {x['habit']}" + (f" (start with {x['start']['repo'].split('/')[-1]}, about {x['start']['minutes']} min)" if x.get("start") else ""))
    print()
    return 0


def cmd_weekly(app, a: argparse.Namespace) -> int:
    from .pdf import available, weekly_pdf
    from .weekly import check_person, message
    if a.preview:
        from datetime import date
        report = check_person(app, a.preview, a.language, [], f"{date.today():%d %b %Y}".lstrip("0"))
        print(re.sub(r"</?[bi]>", "", message(report, a.language)))
        if a.pdf and available():
            Path(a.pdf).write_bytes(weekly_pdf(report, a.language))
            print(f"\n  PDF saved: {a.pdf}")
        elif a.pdf:
            print('\n  PDF needs two more packages: pip install "reporound[pdf]"')
        return 0
    token = os.environ.get("REPOROUND_TELEGRAM_TOKEN", "")
    if not token:
        print("  Put REPOROUND_TELEGRAM_TOKEN in .env first (from @BotFather, see START-HERE.md). Without Telegram: reporound weekly --preview your-name")
        return 2
    from .bot import Bot
    from .people import People
    from .telegram import Telegram, TelegramError
    bot = Bot(app, People(app.cfg.data_dir / "weekly.db"), Telegram(token), os.environ.get("REPOROUND_TIMEZONE", "Asia/Kolkata"))
    try:
        bot.run()
    except TelegramError as e:
        print(f"  {e}. Check REPOROUND_TELEGRAM_TOKEN in .env.")
        return 2
    except KeyboardInterrupt:
        print("  Stopped.")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows would stop at the first Telugu letter in `> file`
    a = parser().parse_args(argv)
    if a.cmd in (None, "web"):
        return cmd_web(a)
    from .service import App
    app = App()
    on = _color() and not getattr(a, "md", False)
    try:
        if a.cmd == "weekly":
            return cmd_weekly(app, a)
        return {"review": cmd_review, "profile": cmd_profile, "friend": cmd_friend}[a.cmd](app, a, on)
    except GitHubError as e:
        print(f"  {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
