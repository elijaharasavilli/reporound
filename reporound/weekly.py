"""The weekly check: every Monday the public repos of each person are reviewed, and a short message with a PDF goes to Telegram.

Only the owner can let people in. The checks use the rules only, no AI key, so they cost nothing and give the same answer for the
same code. This file makes the report; bot.py talks to people and looks at the clock.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from html import escape

from . import __version__, github
from .plan import URGENT, fix_plan
from .service import App

REPOS = 12  # of one person, the ones pushed last
TOP = 5
WORDS = {
    "English": dict(first="Your first check: {n} repos, {a} out of 100 on average.", up="Average {a}, up {d} since last week. Well done.",
                    same="Average {a}, same as last week. One small repair is a good start.", down="Average {a}, down {d} since last week. See what is new.",
                    one="If you do only one thing", min="about {m} minutes", fixed="Repaired since last week", streak="{s} weeks in a row with a repair!",
                    clean="Nothing to fix. Practise explaining your code this week.", more="The PDF has {n} more, with the time for each.",
                    rules="RepoRound has new rules since last week, so a part of the change comes from them.",
                    alert="A secret key is open in {r}. Cancel it today, before anything else."),
    "Telugu": dict(first="మీ మొదటి check: {n} repos, సగటున 100 కి {a}.", up="సగటు {a}, గత వారం కంటే {d} ఎక్కువ. చాలా బాగుంది.",
                   same="సగటు {a}, గత వారం లాగే ఉంది. ఒక్క చిన్న మార్పుతో మొదలుపెట్టండి.", down="సగటు {a}, గత వారం కంటే {d} తక్కువ. కొత్తగా ఏం వచ్చిందో చూడండి.",
                   one="ఒక్క పని మాత్రమే చేస్తే, ఇది చేయండి", min="సుమారు {m} నిమిషాలు", fixed="గత వారం నుంచి సరిచేసినవి", streak="వరుసగా {s} వారాలు ఏదో ఒకటి సరిచేశారు!",
                   clean="సరిచేయాల్సింది ఏమీ లేదు. ఈ వారం మీ code ని వివరించడం practice చేయండి.", more="PDF లో ఇంకా {n} ఉన్నాయి, ఒక్కోదానికి సమయంతో.",
                   rules="గత వారం తర్వాత RepoRound rules మారాయి, అందుకే మార్పులో కొంత వాటి వల్ల.",
                   alert="{r} లో secret key అందరికీ కనిపిస్తోంది. అన్నిటికంటే ముందు, ఈ రోజే దాన్ని cancel చేయండి."),
    "Hindi": dict(first="आपकी पहली जाँच: {n} repos, औसत 100 में से {a}.", up="औसत {a}, पिछले हफ़्ते से {d} ज़्यादा. बहुत बढ़िया.",
                  same="औसत {a}, पिछले हफ़्ते जितना ही. एक छोटे सुधार से शुरू करें.", down="औसत {a}, पिछले हफ़्ते से {d} कम. देखें नया क्या आया है.",
                  one="अगर एक ही काम करना हो, तो यह करें", min="लगभग {m} मिनट", fixed="पिछले हफ़्ते से ठीक किया", streak="लगातार {s} हफ़्ते कुछ न कुछ ठीक किया!",
                  clean="ठीक करने को कुछ नहीं है. इस हफ़्ते अपना code समझाने की practice करें.", more="PDF में {n} और हैं, हर एक के समय के साथ.",
                  rules="पिछले हफ़्ते के बाद RepoRound के rules बदले हैं, इसलिए कुछ बदलाव उनकी वजह से है.",
                  alert="{r} में secret key सबको दिख रही है. सबसे पहले, आज ही उसे cancel करें."),
    "Tamil": dict(first="உங்கள் முதல் check: {n} repos, சராசரி 100 க்கு {a}.", up="சராசரி {a}, கடந்த வாரத்தை விட {d} அதிகம். மிக நன்று.",
                  same="சராசரி {a}, கடந்த வாரம் போலவே உள்ளது. ஒரு சிறிய மாற்றத்தில் தொடங்குங்கள்.", down="சராசரி {a}, கடந்த வாரத்தை விட {d} குறைவு. புதிதாக என்ன வந்தது என்று பாருங்கள்.",
                  one="ஒரே ஒரு வேலை செய்வதானால், இதை செய்யுங்கள்", min="சுமார் {m} நிமிடங்கள்", fixed="கடந்த வாரத்திலிருந்து சரி செய்தவை", streak="தொடர்ந்து {s} வாரங்கள் ஏதாவது ஒன்றை சரி செய்தீர்கள்!",
                  clean="சரி செய்ய எதுவும் இல்லை. இந்த வாரம் உங்கள் code ஐ விளக்க practice செய்யுங்கள்.", more="PDF இல் இன்னும் {n} உள்ளன, ஒவ்வொன்றுக்கும் நேரத்துடன்.",
                  rules="கடந்த வாரத்திற்குப் பிறகு RepoRound rules மாறியுள்ளன, அதனால் மாற்றத்தில் ஒரு பகுதி அவற்றால்.",
                  alert="{r} இல் secret key எல்லோருக்கும் தெரிகிறது. எல்லாவற்றுக்கும் முன், இன்றே அதை cancel செய்யுங்கள்."),
}


def last_monday(now: datetime, weekday: int = 0, hour: int = 9) -> datetime:
    """The newest moment when a report was due."""
    due = (now - timedelta(days=(now.weekday() - weekday) % 7)).replace(hour=hour, minute=0, second=0, microsecond=0)
    return due if due <= now else due - timedelta(days=7)


def _short(repo: str) -> str:
    return repo.split("/")[-1]


def _top(reviews: list[dict], language: str) -> list[dict]:
    """The best next steps over all repos: leaked keys first, then the most points for each minute."""
    steps = [{**s, "repo": _short(r["repo"])} for r in reviews for s in fix_plan(r["data"], language)["steps"]]
    steps.sort(key=lambda s: (not s["urgent"], -s["points"] / s["minutes"], s["minutes"]))
    return steps[:TOP]


def _headline(now: dict, last: dict | None, w: dict) -> str:
    if not last:
        return w["first"].format(n=len(now["repos"]), a=now["average"])
    d = now["average"] - last["average"]
    return w["up" if d > 0 else "down" if d < 0 else "same"].format(a=now["average"], d=abs(d))


def check_person(app: App, user: str, language: str, past: list[dict], today: str) -> dict:
    """Review the repos of one person and put this week next to the last one. past: the saved weeks, oldest first."""
    w = WORDS.get(language, WORDS["English"])
    repos = [r for r in github.list_repos(user, app.cfg.github_token, client=app.http_client) if not r.archived and not r.is_profile_page][:REPOS]
    reviews = []
    for info in repos:
        try:
            reviews.append(app.review_repo(info.full_name, use_ai=False, info=info))
        except github.GitHubError:
            continue  # one repo that can't be read must not cost the whole report
    if not reviews:
        raise github.GitHubError(f"{user} has no public repos that could be read.")
    last = past[-1] if past else None
    before = {r["name"]: r for r in last["repos"]} if last else {}
    rows, fixed = [], []
    for r in sorted(reviews, key=lambda r: -r["score"]):
        old, now_ids = before.get(_short(r["repo"])), {f["id"] for f in r["data"]["findings"]}
        rows.append({"name": _short(r["repo"]), "score": r["score"], "delta": r["score"] - old["score"] if old else 0,
                     "open": {f["id"]: f["title"] for f in r["data"]["findings"]}})
        fixed += [f"{_short(r['repo'])}: {title}" for id_, title in (old["open"] if old else {}).items() if id_ not in now_ids]
    out = {"user": user, "date": today, "version": __version__, "average": round(sum(r["score"] for r in rows) / len(rows)), "repos": rows,
           "fixed": fixed, "new_rules": bool(last and last["version"] != __version__), "top": _top(reviews, language)}
    out["streak"] = _streak([*past, out])
    out["headline"] = _headline(out, last, w)
    leaks = sorted({_short(r["repo"]) for r in reviews if any(f["id"] in URGENT for f in r["data"]["findings"])})
    out["alert"] = w["alert"].format(r=", ".join(leaks)) if leaks else ""
    out["weeks"] = [p["average"] for p in past[-7:]] + [out["average"]]
    return out


def _streak(weeks: list[dict]) -> int:
    n = 0
    for w in reversed(weeks):
        if not w["fixed"]:
            break
        n += 1
    return n


def message(report: dict, language: str) -> str:
    """Short enough to read while waiting for a bus. Everything else is in the PDF."""
    w, top = WORDS.get(language, WORDS["English"]), report["top"]
    out = [f"<b>RepoRound · {escape(report['user'])} · {report['date']}</b>", "", escape(report["headline"])]
    if report["streak"] > 1:
        out.append(w["streak"].format(s=report["streak"]))
    if report["new_rules"]:
        out.append(f"<i>{w['rules']}</i>")
    if report["alert"]:
        out += ["", f"<b>{escape(report['alert'])}</b>"]
    if report["fixed"]:
        out += ["", f"<b>{w['fixed']}</b>"] + [f"✅ {escape(x)}" for x in report["fixed"][:3]]
    if top:
        s = top[0]
        out += ["", f"<b>{w['one']}</b>", f"{escape(s['repo'])}: {escape(s['title'])} ({w['min'].format(m=s['minutes'])})", escape(s["simple"] or s["fix"])]
        if len(top) > 1:
            out += ["", w["more"].format(n=len(top) - 1)]
    else:
        out += ["", w["clean"]]
    return "\n".join(out)
