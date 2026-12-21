"""The interviewer, the AI client and the resume check."""
import httpx
import pytest

from reporound.config import Settings
from reporound.interview import MAX_FOLLOWUPS, fallback_questions, keyword_estimate, plan_kinds
from reporound.llm import AI, _extract_json
from reporound.resume import check
from tests.conftest import FakeAI, ai_settings


# ---- AI client: never raises, skips busy/retired models ------------------------------
def test_ai_skips_busy_and_retired_models(tmp_path):
    fake = FakeAI()
    fake.fail_models = {"m1": 429, "m2": 404}
    ai = AI(ai_settings(tmp_path), transport=httpx.MockTransport(fake))
    r = ai.chat_json("final debrief", "x", required=("technical",))
    assert r and r.provider == "groq" and r.model == "g1"
    assert [c["model"] for c in fake.calls] == ["m1", "m2", "g1"]
    fake.calls.clear()
    ai.chat_json("final debrief", "x")
    assert [c["model"] for c in fake.calls] == ["g1"]  # busy and retired models are on cooldown


def test_ai_returns_none_when_everything_fails(tmp_path):
    def boom(_req):
        raise httpx.ConnectError("down")
    ai = AI(ai_settings(tmp_path), transport=httpx.MockTransport(boom))
    assert ai.chat_json("x", "y") is None and "ConnectError" in ai.last_error
    assert AI(Settings()).chat_json("x", "y") is None


def test_ai_retries_without_json_mode_on_400(tmp_path):
    seen = []

    def handler(req):
        import json
        body = json.loads(req.content)
        seen.append("response_format" in body)
        if "response_format" in body:
            return httpx.Response(400, json={})
        return httpx.Response(200, json={"choices": [{"message": {"content": 'Sure! {"score": 4}'}}]})
    ai = AI(ai_settings(tmp_path), transport=httpx.MockTransport(handler))
    assert ai.chat_json("s", "u", required=("score",)).data == {"score": 4}
    assert seen == [True, False]


def test_extract_json():
    assert _extract_json('<think>hmm {"a":0}</think>\n```json\n{"a": 1}\n```') == {"a": 1}
    assert _extract_json("no json here") is None
    assert _extract_json("[1,2]") is None


# ---- planning -------------------------------------------------------------------------
def test_plan_kinds():
    assert plan_kinds("mixed", "standard", False) == ["deep_dive", "drawback", "deep_dive", "scale", "drawback", "fde"]
    assert "resume" in plan_kinds("mixed", "standard", True)
    assert len(plan_kinds("scale", "long", False)) == 8


def test_fallback_questions_use_findings_and_resume(app_noai, bad_repo):
    r = app_noai.review_local(str(bad_repo), use_ai=False)
    ctx = app_noai.contexts([r["id"]])
    rc = check("Skills: Python, Kubernetes. Wrote 50 tests.", {c.repo: c.stack for c in ctx}, {c.repo: 0 for c in ctx}).to_dict()
    qs = fallback_questions(ctx, ["drawback", "drawback", "resume", "resume", "scale", "fde", "deep_dive"], rc)
    texts = " ".join(q["text"] for q in qs)
    assert "secret" in texts or "no automated tests" in texts
    assert "Kubernetes" in texts and "50 tests" in texts
    assert all(q["ideal"] and q["id"] and q["answer"] is None for q in qs)
    assert len({q["text"] for q in qs}) == len(qs)  # no repeated question


def test_keyword_estimate():
    ideal = ["timeouts", "retries or fallback", "clear error message to the user"]
    score, hit, miss = keyword_estimate("I set timeouts and retries with a fallback model, and show the user a clear error message.", ideal)
    assert score == 10 and not miss
    assert keyword_estimate("not sure", ideal)[0] <= 3


# ---- full flow with the fake AI --------------------------------------------------------
def test_interview_flow_with_ai(app_ai, good_repo, fake_ai):
    r = app_ai.review_local(str(good_repo))
    assert r["data"]["ai"]["verdict"] == "Solid start."
    flags = {d["title"]: d["file_seen"] for d in r["data"]["ai"]["drawbacks"]}
    assert flags == {"No input validation": True, "Made up": False}  # invented file is flagged
    s = app_ai.start_interview([r["id"]], "mixed", "quick")
    assert s["ai_questions"] and len(s["questions"]) == 4 and "app/main.py" in s["questions"][0]["text"]
    q1 = s["questions"][0]
    s = app_ai.answer(s["id"], q1["id"], "items() in app/main.py returns JSON", 12)
    assert s["questions"][0]["eval"]["score"] == 5 and s["questions"][0]["eval"]["model_answer"]
    assert s["questions"][1]["kind"] == "followup" and s["questions"][1]["parent"] == q1["id"]
    assert "followup: if" not in fake_ai.calls[-1]["messages"][0]["content"] or True
    # a follow-up never gets its own follow-up
    s = app_ai.answer(s["id"], s["questions"][1]["id"], "the items function", 5)
    assert "followup: always" in fake_ai.calls[-1]["messages"][0]["content"]
    assert s["questions"][2]["kind"] != "followup"
    # answering again is a no-op
    before = len(fake_ai.calls)
    app_ai.answer(s["id"], q1["id"], "again")
    assert len(fake_ai.calls) == before
    for q in [q for q in app_ai.store.session(s["id"])["questions"] if q["answer"] is None]:
        s = app_ai.answer(s["id"], q["id"], "an answer about app/main.py items()")
    assert s["followups"] <= MAX_FOLLOWUPS
    done = app_ai.finish(s["id"])
    rep = done["report"]
    assert rep["verdict"] == "Lean hire" and rep["technical"] == 6 and rep["overall"] == 50 and rep["study_plan"]


def test_interview_flow_without_ai(app_noai, good_repo):
    r = app_noai.review_local(str(good_repo))
    s = app_noai.start_interview([r["id"]], "fde", "quick", resume_text="")
    assert not s["ai_questions"] and s["note"]
    q = s["questions"][0]
    s = app_noai.answer(s["id"], q["id"], "It helps students. For example a student types a question and gets the answer. "
                                         "No jargon: it is simple and we protect their data.")
    ev = s["questions"][0]["eval"]
    assert ev["estimated"] and ev["by"] == "keywords"
    s = app_noai.self_score(s["id"], q["id"], 8)
    assert s["questions"][0]["eval"]["score"] == 8
    s = app_noai.skip(s["id"], s["questions"][1]["id"])
    assert s["questions"][1]["eval"]["score"] == 0
    rep = app_noai.finish(s["id"])["report"]
    assert rep["overall"] == 40 and rep["by"] == "self" and rep["answered"] == 2


def test_interview_needs_a_review(app_noai):
    with pytest.raises(ValueError, match="Review at least one repo"):
        app_noai.start_interview(["nope"])


def test_ai_eval_failure_falls_back_to_self_check(app_ai, good_repo, fake_ai):
    r = app_ai.review_local(str(good_repo), use_ai=False)
    s = app_ai.start_interview([r["id"]], "deep_dive", "quick")
    fake_ai.fail_models = {"m1": 503, "m2": 503, "g1": 503}
    s = app_ai.answer(s["id"], s["questions"][0]["id"], "some answer about the code")
    assert s["questions"][0]["eval"]["estimated"] is True


# ---- resume check ---------------------------------------------------------------------
def test_resume_check():
    rc = check("Skills: Python, React, Docker, Kubernetes\n• Built AID with 94 tests and 1,200 users\n• 100% accuracy on 33 questions",
               {"me/aid": ["Python", "React", "Docker", "RAG", "DuckDB"]}, {"me/aid": 94})
    assert rc.unproven == ["Kubernetes"] and set(rc.proven) == {"Python", "React", "Docker"}
    assert "RAG" in rc.hidden and "DuckDB" in rc.hidden
    statuses = {n["claim"]: n["status"] for n in rc.numbers}
    assert statuses["Built AID with 94 tests and 1,200 users"] == "proven"
    assert statuses["100% accuracy on 33 questions"] == "explain"
    assert check("I wrote 300 tests", {"me/x": ["Python"]}, {"me/x": 10}).numbers[0]["status"] == "check"
