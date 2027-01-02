"""Compare with a friend: two repos, or two whole GitHub profiles. Not who is better, but what you can learn from each other.

A habit is something a repo has or not (tests, a live link, a licence). For a profile it is the part of the repos that have it.
"""
from __future__ import annotations

from .plan import URGENT, minutes
from .simple import explain, group

HABITS = {  # problem id: what a repo WITHOUT this problem has
    "secrets": "No leaked keys", "no-tests": "Automated tests", "no-ci": "Tests that run at every push", "no-readme": "A README",
    "short-readme": "A README that explains the project", "readme-sections": "A README with all the basics",
    "no-visuals": "A picture or video in the README", "no-live-demo": "A live link or a demo video", "no-license": "A licence",
    "no-gitignore": "A .gitignore", "no-deps": "A list of the packages it needs", "no-env-example": "An example of the settings (.env.example)",
    "no-description": "A description on GitHub", "no-topics": "Topics, so people find it", "long-funcs": "Short functions",
    "bare-except": "Errors that are not hidden", "duplicates": "No copied code", "big-files": "Small files", "few-tests": "Enough tests for its size",
    "sql": "Safe database queries", "shell": "Safe computer commands",
}
NEEDS_CODE = {"no-tests", "no-ci", "few-tests", "long-funcs", "bare-except", "duplicates", "big-files", "no-deps", "sql", "shell", "no-env-example"}
COVERS = {"no-readme": ("short-readme", "readme-sections", "no-visuals"), "no-tests": ("few-tests",)}  # without a README it has no good README either


def _problems(review: dict) -> set[str]:
    found = {group(f["id"]) for f in review["data"]["findings"]}
    return found | {x for k in found & set(COVERS) for x in COVERS[k]}


def _rate(reviews: list[dict], habit: str) -> float | None:
    """The part of these repos that have the habit. None when none of them can show it (no code in them)."""
    fit = [r for r in reviews if habit not in NEEDS_CODE or r["data"]["stats"].get("code_files")]
    return sum(habit not in _problems(r) for r in fit) / len(fit) if fit else None


def _start_with(reviews: list[dict], habit: str) -> dict:
    """Your best repo that misses this: a small repair in a strong repo shows the most."""
    for r in sorted(reviews, key=lambda r: -r["score"]):
        for f in r["data"]["findings"]:
            if group(f["id"]) == habit or group(f["id"]) in COVERS and habit in COVERS[group(f["id"])]:
                return {"repo": r["repo"], "review": r["id"], "minutes": minutes(f), "fix": f["fix"], "cost": f["cost"]}
    return {}


def proud(fixed: list[dict]) -> list[str]:
    """Repairs as something good to show in public. That a key was once open stays out: old versions may still hold it."""
    good = [HABITS[group(f["id"])] for f in fixed if group(f["id"]) in HABITS and f["id"] not in URGENT]
    other = [f["title"] for f in fixed if group(f["id"]) not in HABITS and f["id"] not in URGENT]
    return list(dict.fromkeys(good + other))


def _side(name: str, reviews: list[dict]) -> dict:
    best = max(reviews, key=lambda r: r["score"])
    return {"name": name, "score": round(sum(r["score"] for r in reviews) / len(reviews)), "repos": len(reviews),
            "best": {"repo": best["repo"], "score": best["score"], "id": best["id"]},
            "tests": sum(r["data"]["stats"].get("tests", 0) for r in reviews),
            "list": [{"id": r["id"], "repo": r["repo"], "score": r["score"]} for r in sorted(reviews, key=lambda r: -r["score"])]}


def _categories(a: list[dict], b: list[dict]) -> list[dict]:
    def percent(reviews: list[dict], name: str) -> int | None:
        got = [r["data"]["categories"][name] for r in reviews if not r["data"]["categories"][name].get("skipped")]
        return round(100 * sum(c["score"] for c in got) / sum(c["max"] for c in got)) if got else None
    return [{"name": n, "you": percent(a, n), "friend": percent(b, n)} for n in a[0]["data"]["categories"]]


def compare_friends(you: tuple[str, list[dict]], friend: tuple[str, list[dict]], language: str = "English") -> dict:
    """you / friend: (name, saved reviews). Returns what each side can show, and what you can take over from the other."""
    (my_name, mine), (their_name, theirs) = you, friend
    learn, teach, both = [], [], []
    for habit, words in HABITS.items():
        a, b = _rate(mine, habit), _rate(theirs, habit)
        if a is None or b is None:
            continue
        row = {"id": habit, "habit": words, "you": round(100 * a), "friend": round(100 * b)}
        if b > a:
            learn.append({**row, "simple": explain(habit, language), "start": _start_with(mine, habit)})
        elif a > b:
            teach.append(row)
        elif a == 0:
            both.append(row)
    covered = {x for r in learn for x in COVERS.get(r["id"], ())}  # "write tests" is enough, "write enough tests" comes later
    learn = [r for r in learn if r["id"] not in covered]
    learn.sort(key=lambda r: (r["you"] - r["friend"]) * r["start"].get("cost", 1))  # what counts most in the score comes first
    teach.sort(key=lambda r: r["friend"] - r["you"])
    return {"you": _side(my_name, mine), "friend": _side(their_name, theirs), "categories": _categories(mine, theirs),
            "learn": learn[:5], "teach": teach[:5], "together": both[:3]}
