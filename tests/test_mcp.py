"""RepoRound's MCP server, called through a real MCP client (in memory)."""
from __future__ import annotations

import json

import anyio
import pytest

mcp_lib = pytest.importorskip("mcp")

from mcp import Client  # noqa: E402

from reporound import mcp_server  # noqa: E402


def call(name: str, args: dict | None = None) -> dict:
    async def go():
        async with Client(mcp_server.mcp) as c:
            r = await c.call_tool(name, args or {})
            if r.is_error:
                return {"__error__": r.content[0].text}
            return r.structured_content if r.structured_content is not None else json.loads(r.content[0].text)
    out = anyio.run(go)
    if "__error__" in out:
        raise RuntimeError(out["__error__"])
    return out


@pytest.fixture(autouse=True)
def isolated_app(app_noai):
    mcp_server.use_app(app_noai)
    yield app_noai
    mcp_server.use_app(None)


def test_tools_are_listed_with_clear_names():
    async def go():
        async with Client(mcp_server.mcp) as c:
            return {t.name for t in (await c.list_tools()).tools}
    names = anyio.run(go)
    assert {"review_repo", "review_profile", "get_fix_prompts", "compare_with_last", "list_reviews",
            "start_interview", "answer_question", "finish_interview"} <= names


def test_review_a_local_folder_gives_score_and_fix_list(bad_repo):
    r = call("review_repo", {"target": str(bad_repo)})
    assert r["repo"] == "local/bad" and 0 <= r["score"] <= 100 and r["grade"] in "ABCDF"
    assert r["findings"] and {"title", "severity", "points", "fix", "where"} <= set(r["findings"][0])
    assert r["findings"][0]["points"] >= r["findings"][-1]["points"]  # most points first
    assert set(r["categories"]) == {"Security", "Testing & CI", "Code quality", "Documentation", "Project hygiene", "Recruiter appeal"}


def test_the_fix_loop_shows_the_change(good_repo, bad_repo):
    first = call("review_repo", {"target": str(bad_repo)})
    prompts = call("get_fix_prompts", {"review_id": first["review_id"]})
    assert len(prompts["findings"]) == len(first["findings"]) + first["more_findings"]
    # "fix" the repo: replace it with the good one, then review again
    for p in bad_repo.rglob("*"):
        if p.is_file():
            p.unlink()
    for p in good_repo.rglob("*"):
        if p.is_file():
            dest = bad_repo / p.relative_to(good_repo)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(p.read_bytes())
    second = call("review_repo", {"target": str(bad_repo)})
    assert second["previous_score"] == first["score"] and second["score"] > first["score"]
    c = call("compare_with_last", {"review_id": second["review_id"]})
    assert c["delta"] == second["score"] - first["score"] and c["fixed"]
    listed = call("list_reviews")["reviews"]
    assert listed[0]["history"] == [first["score"], second["score"]]


def test_first_review_has_nothing_to_compare(good_repo):
    r = call("review_repo", {"target": str(good_repo)})
    assert call("compare_with_last", {"review_id": r["review_id"]})["first"] is True


def test_unknown_review_is_a_clear_error():
    with pytest.raises(RuntimeError, match="Review not found"):
        call("get_fix_prompts", {"review_id": "nope"})


def test_mock_interview_from_start_to_report(good_repo):
    r = call("review_repo", {"target": str(good_repo)})
    s = call("start_interview", {"review_ids": [r["review_id"]], "length": "quick"})
    assert s["questions"] == 4 and s["question"]["text"]
    q = s["question"]
    answered = 0
    while q and answered < 10:
        out = call("answer_question", {"session_id": s["session_id"], "question_id": q["question_id"],
                                       "answer": "items() in app/main.py returns a list as JSON through FastAPI."})
        assert out["score"] is not None
        q = out["next_question"]
        answered += 1
    rep = call("finish_interview", {"session_id": s["session_id"]})["report"]
    assert 0 <= rep["overall"] <= 100 and rep["answered"] >= 4
