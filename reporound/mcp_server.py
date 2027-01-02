"""RepoRound as an MCP server: Claude, Claude Code or Cursor can review a repo, fix it, and review again.

Run it with `reporound-mcp` (stdio). The AI assistant you use IS the AI here, so by default RepoRound only gives
hard facts (static checks, exact files and lines, fix prompts) and needs no AI key. Reviews are saved in the same
place as the web app, so they show up there too.

The "fix loop": "Make my repo score 100" → review_repo → fix each item → review_repo again → compare_with_last.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import functools

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import __version__, github
from .plan import fix_plan
from .prompts import review_prompts
from .service import App

INSTRUCTIONS = """RepoRound reviews GitHub repos (or a folder on this computer) the way a senior engineer and a recruiter would:
a score out of 100 in 6 categories, and a fix list sorted by how many points each item costs, with the exact file and line.

Typical uses:
- "Review my repo" or "how does my GitHub look": review_repo (one repo) or review_profile (all of a user's repos).
- "Make my repo score 100": review_repo, then fix the items one by one (get_fix_prompts has a ready prompt for each,
  with rules: smallest change, keep the public API, add a test). Then review_repo again and compare_with_last to prove
  the score went up. Items marked manual are GitHub settings the user must change by hand: tell them the steps.
- "Interview me on my code": start_interview, ask each question, send the user's answer with answer_question,
  then finish_interview for the report.
For a folder on this computer, pass its full path as the target. Reviews never run the repo's code."""

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)
WRITES = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
MAX_FINDINGS = 25

_app: App | None = None


def app() -> App:
    global _app
    if _app is None:
        _app = App()
    return _app


def use_app(a: App | None) -> None:
    """For tests: run the tools against a given App (its own store and fake AI)."""
    global _app
    _app = a


def friendly(fn):
    """Errors the user can act on (bad repo name, private repo, unknown id) reach the assistant as clear text."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (ValueError, KeyError, github.GitHubError) as e:
            raise ToolError(str(e).strip("'\"") or type(e).__name__) from e
    return wrapper


def _summary(r: dict) -> dict[str, Any]:
    """A saved review, trimmed to what an assistant needs to act on it."""
    d = r["data"]
    ai = d.get("ai") or {}
    findings = [{"n": i, "title": f["title"], "severity": f["severity"], "category": f["category"],
                 "points": round(f["cost"], 1), "fix": f["fix"], "where": f["where"][:5]}
                for i, f in enumerate(d["findings"][:MAX_FINDINGS])]
    out: dict[str, Any] = {
        "review_id": r["id"], "repo": d["repo"], "score": d["score"], "grade": d["grade"],
        "previous_score": d.get("previous_score"),
        "categories": {k: (None if c.get("skipped") else f"{c['score']:g}/{c['max']}") for k, c in d["categories"].items()},
        "findings": findings, "more_findings": max(0, len(d["findings"]) - MAX_FINDINGS),
        "strengths": d["strengths"], "reporound_version": d.get("version", __version__),
    }
    if ai.get("drawbacks"):
        out["ai_notes"] = [{"title": x["title"], "file": x.get("file", ""), "severity": x["severity"], "why": x["why"],
                            "fix": x["fix"], "checked": x.get("check", "")} for x in ai["drawbacks"]]
    if not d["findings"]:
        out["next"] = "Nothing to fix. Offer the user a mock interview on this repo (start_interview)."
    return out


def _question(q: dict | None) -> dict[str, Any] | None:
    if not q:
        return None
    return {"question_id": q["id"], "kind": q.get("kind_label", q.get("kind", "")), "repo": q.get("repo", ""), "text": q["text"]}


def _next_question(s: dict) -> dict[str, Any] | None:
    return _question(next((q for q in s["questions"] if q.get("answer") is None), None))


# ---------------------------------------------------------------- the server
mcp = MCPServer(
    name="reporound",
    title="RepoRound",
    description="Reviews GitHub repos like a senior engineer and a recruiter: score, fix list with exact lines, "
                "fix prompts, before and after, and mock interviews about your own code.",
    instructions=INSTRUCTIONS,
    website_url="https://github.com/elijaharasavilli/reporound",
    version=__version__,
)


@mcp.tool(title="Review a repo", annotations=READ_ONLY, structured_output=True)
@friendly
def review_repo(target: str, use_ai: bool = False) -> dict[str, Any]:
    """Review one repo and return its score, the 6 category scores and the fix list (most points first, with file:line).

    target: "owner/repo", a GitHub link, or the full path of a folder on this computer.
    use_ai: also run RepoRound's own AI reviewer (needs a Gemini or Groq key in RepoRound's .env). Usually leave it off:
    you can read the code yourself.
    Call it again after fixing things: the result's previous_score shows the change, and compare_with_last lists it."""
    started = time.time()
    a = app()
    folder = Path(target).expanduser()
    if folder.is_dir():
        r = a.review_local(str(folder), use_ai=use_ai)
    else:
        r = a.review_repo(target, use_ai=use_ai)
    out = _summary(r)
    out["seconds"] = round(time.time() - started, 1)
    return out


@mcp.tool(title="Review all repos of a user", annotations=READ_ONLY, structured_output=True)
@friendly
def review_profile(username: str, limit: int = 12) -> dict[str, Any]:
    """Review a GitHub user's public repos (not forks or archived ones, newest first, at most `limit`).
    Returns each repo's score, which repos to pin on the profile, which to improve or archive, the most urgent fixes
    across all repos, and any repo with a possibly leaked key."""
    a = app()
    job: dict[str, Any] = {"id": "mcp", "status": "running", "done": 0, "total": 1, "current": "", "results": [], "error": ""}
    a._run_job(job, "user", {"user": username, "use_ai": False, "limit": max(1, min(limit, 30))})
    if job["status"] == "error":
        raise ValueError(job["error"])
    return {"user": username, "repos": job["results"], "portfolio": job.get("portfolio", {})}


@mcp.tool(title="Get fix prompts", annotations=READ_ONLY, structured_output=True)
@friendly
def get_fix_prompts(review_id: str) -> dict[str, Any]:
    """A ready, detailed prompt for every item of a review (same order as the findings), with the file, the fix and how to
    prove it worked. `manual` lists items that are GitHub settings (description, topics, website) the user changes by hand."""
    r = app().store.review(review_id)
    if not r:
        raise ToolError("Review not found. Run review_repo first and use its review_id.")
    return review_prompts(r)


@mcp.tool(title="Compare with the last review", annotations=READ_ONLY, structured_output=True)
@friendly
def compare_with_last(review_id: str) -> dict[str, Any]:
    """What changed since the review before this one of the same repo: score change, fixed items, new items, and how each
    category moved. Use it after fixing and reviewing again, to show the user the proof."""
    c = app().compare_with_previous(review_id)
    return c or {"first": True, "note": "This is the first review of this repo, so there is nothing to compare yet."}


@mcp.tool(title="What to fix first", annotations=READ_ONLY, structured_output=True)
@friendly
def get_fix_plan(review_id: str, minutes: int = 60) -> dict[str, Any]:
    """The best repairs for the time the user has, with the score they would reach. Minutes are a guess for doing it by hand."""
    r = app().store.review(review_id)
    if not r:
        raise ValueError("Review not found.")
    plan = fix_plan(r["data"], budgets=(max(5, min(minutes, 600)),))
    chosen = plan["budgets"][0]
    return {"score_now": plan["score"], "score_after": chosen["score"], "minutes": chosen["minutes"], "before_anything_else": plan["alert"],
            "steps": [s for s in plan["steps"] if s["n"] in chosen["steps"]]}


@mcp.tool(title="List past reviews", annotations=READ_ONLY, structured_output=True)
@friendly
def list_reviews(limit: int = 20) -> dict[str, Any]:
    """The latest saved reviews (one per repo) with their score history, newest first."""
    rows = app().store.reviews()[: max(1, min(limit, 100))]
    return {"reviews": [{"review_id": r["id"], "repo": r["repo"], "score": r["score"],
                         "history": [h["score"] for h in r.get("history", [])]} for r in rows]}


@mcp.tool(title="Start a mock interview", annotations=WRITES, structured_output=True)
@friendly
def start_interview(review_ids: list[str], round_type: str = "mixed", length: str = "quick", level: str = "fresher") -> dict[str, Any]:
    """Start a mock interview about up to 3 reviewed repos. Questions are about the real files and the weak spots.

    round_type: mixed, deep_dive, drawback, scale or fde. length: quick (4), standard (6) or long (8). level: fresher or junior.
    Ask the user each question in turn and send their own answer with answer_question. Don't answer for them."""
    s = app().start_interview(review_ids, round_type, length, level)
    return {"session_id": s["id"], "round": s.get("round_label", round_type), "questions": len(s["questions"]),
            "question": _next_question(s)}


@mcp.tool(title="Answer an interview question", annotations=WRITES, structured_output=True)
@friendly
def answer_question(session_id: str, question_id: str, answer: str) -> dict[str, Any]:
    """Send the user's answer. Returns the score (0 to 10), what was good, what was missing, a model answer, and the next
    question (a follow-up if the answer was vague). When there is no next question, call finish_interview."""
    s = app().answer(session_id, question_id, answer)
    q = next(x for x in s["questions"] if x["id"] == question_id)
    e = q.get("eval") or {}
    return {"score": e.get("score"), "verdict": e.get("verdict", ""), "feedback": e.get("feedback", ""),
            "good": e.get("good", []), "missing": e.get("missing", []), "model_answer": e.get("model_answer", ""),
            "next_question": _next_question(s)}


@mcp.tool(title="Finish the interview", annotations=WRITES, structured_output=True)
@friendly
def finish_interview(session_id: str) -> dict[str, Any]:
    """End the interview and get the report: overall score out of 100, verdict, strengths, what to work on and a study plan."""
    s = app().finish(session_id)
    return {"session_id": s["id"], "report": s.get("report", {})}


def main() -> None:
    """Entry point of `reporound-mcp`: talks MCP over stdin and stdout."""
    try:
        mcp.run()
    except github.GitHubError as e:  # pragma: no cover - only on a broken start
        raise SystemExit(str(e)) from e


if __name__ == "__main__":
    main()
