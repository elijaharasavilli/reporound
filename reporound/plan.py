"""Fix plan by time: what to fix first when you have 15 minutes, one hour or an afternoon.

Every finding gets two numbers. Minutes: a guess for a student who does it by hand. Points: how far the score really moves,
counted with the same rules as the review. Leaked keys always come first, then the most points for each minute.
"""
from __future__ import annotations

from .review import SHOWCASE_CAP, grade
from .simple import LEAK, explain, group

MINUTES = {  # a guess for one repair, by hand. Many places of the same problem take longer, see minutes().
    "secrets": 30, "env-committed": 20, "password": 10, "run-text": 20, "shell": 15, "sql": 15, "pickle": 20, "https": 5, "timeout": 5,
    "open-door": 5, "weak-hash": 15, "random": 10, "security": 10, "cors-any": 10, "debug-on": 5, "xss": 20, "no-tests": 90,
    "few-tests": 60, "no-ci": 15, "ci-no-tests": 10, "long-funcs": 45, "many-args": 30, "bare-except": 10, "big-files": 90,
    "duplicates": 30, "todos": 20, "undefined": 10, "twice": 5, "unused": 5, "syntax": 10, "mutable": 5, "raise-from": 5,
    "bug-pattern": 10, "console": 10, "ts-any": 30, "js-var": 10, "no-readme": 45, "short-readme": 30, "readme-sections": 15,
    "no-visuals": 10, "local-paths": 5, "no-gitignore": 5, "no-license": 2, "no-deps": 10, "unpinned": 10, "no-env-example": 5,
    "junk": 5, "big-blobs": 20, "no-description": 2, "no-topics": 2, "no-live-demo": 45, "stale": 30, "is-fork": 15, "no-code": 60,
}
ONCE = {"no-tests", "few-tests", "no-ci", "unused", "junk", "unpinned", "no-gitignore", "console", "js-var"}  # one job, however many places
URGENT = ("secrets", "env-committed")
BUDGETS = (15, 60, 180)


def minutes(finding: dict) -> int:
    """The first place costs the full time, each other place a third of it (you know the repair by then)."""
    key = group(finding["id"])
    base = MINUTES.get(key, 15)
    more = 0 if key in ONCE else max(0, min(len(finding.get("where") or []), 5) - 1)
    return round(base * (1 + more / 3))


def score_without(data: dict, fixed: set[int]) -> int:
    """The score of this review if the findings with these numbers were gone. With an empty set it is today's score."""
    left = [f for i, f in enumerate(data["findings"]) if i not in fixed]
    counted = {k: c for k, c in data["categories"].items() if not c.get("skipped")}
    got = sum(max(0.0, c["max"] - sum(f["cost"] for f in left if f["category"] == k)) for k, c in counted.items())
    total = round(100 * got / max(sum(c["max"] for c in counted.values()), 1))
    return min(total, SHOWCASE_CAP) if any(f["id"] == "no-code" for f in data["findings"]) else total


def _order(data: dict) -> list[dict]:
    """Best next step first. A category that is at zero gives nothing for a small repair, so points are counted step by step."""
    finds = data["findings"]
    todo, done, out = set(range(len(finds))), set(), []
    now = data["score"]
    while todo:
        def worth(i: int, now: int = now) -> tuple:
            gain = score_without(data, done | {i}) - now
            return finds[i]["id"] in URGENT, gain / minutes(finds[i]), finds[i]["cost"] / minutes(finds[i]), -i
        best = max(todo, key=worth)
        done.add(best)
        todo.discard(best)
        after = score_without(data, done)
        out.append({"n": best, "minutes": minutes(finds[best]), "points": max(0, after - now)})
        now = after
    return out


def _fit(steps: list[dict], budget: int) -> list[dict]:
    left, out = budget, []
    for s in steps:
        if s["minutes"] <= left:
            out.append(s)
            left -= s["minutes"]
    return out


def fix_plan(data: dict, language: str = "English", budgets: tuple[int, ...] = BUDGETS) -> dict:
    """{"steps": every repair in order, "budgets": what fits in each amount of time and the score after it}."""
    steps = []
    for s in _order(data):
        f = data["findings"][s["n"]]
        steps.append({**s, "id": f["id"], "title": f["title"], "severity": f["severity"], "fix": f["fix"], "urgent": f["id"] in URGENT,
                      "where": f["where"][:3], "simple": explain(f["id"], language)})
    plans = []
    for b in budgets:
        chosen = _fit(steps, b)
        after = score_without(data, {s["n"] for s in chosen})
        plans.append({"budget": b, "steps": [s["n"] for s in chosen], "minutes": sum(s["minutes"] for s in chosen),
                      "score": after, "grade": grade(after)})
    return {"score": data["score"], "steps": steps, "budgets": plans,
            "alert": LEAK.get(language, LEAK["English"]) if any(f["id"] in URGENT for f in data["findings"]) else ""}


def plan_markdown(repo: str, plan: dict) -> str:
    by = {s["n"]: s for s in plan["steps"]}
    out = [f"# Fix plan: {repo.removeprefix('local/')} ({plan['score']}/100)", "", "_Minutes are a guess for doing it by hand._"]
    if not plan["steps"]:
        return "\n".join([*out, "", "Nothing to fix. Now practise explaining it."]) + "\n"
    if plan["alert"]:
        out += ["", f"**{plan['alert']}**"]
    for b in plan["budgets"]:
        out += ["", f"## If you have {time_words(b['budget'])}: {plan['score']} → {b['score']}", ""]
        out += [f"- [ ] {by[n]['title']} (about {by[n]['minutes']} min, +{by[n]['points']})" for n in b["steps"]] or ["Nothing fits in this time."]
    return "\n".join(out) + "\n"


def time_words(m: int) -> str:
    return f"{m} minutes" if m < 60 else "1 hour" if m == 60 else f"{m / 60:g} hours"
