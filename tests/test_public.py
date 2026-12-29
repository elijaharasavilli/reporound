"""RepoRound online: strangers share one server, so nobody may see, change or use up what belongs to somebody else."""
import httpx
import pytest
from fastapi.testclient import TestClient

from reporound import github, public
from reporound.web import create_app


@pytest.fixture
def online(app_ai, monkeypatch, good_repo):
    monkeypatch.setenv("REPOROUND_PUBLIC", "1")
    monkeypatch.setenv("REPOROUND_AI_PER_VISITOR", "3")
    state = {"private": False, "downloads": 0, "tokens": [], "pushed": "2026-12-01T10:00:00Z"}
    monkeypatch.setattr(github, "repo_info", lambda o, n, *a, **k: github.RepoInfo(o, n, private=state["private"], pushed_at=state["pushed"]))

    def download(owner, name, dest, token, max_mb):
        state["downloads"] += 1
        state["tokens"].append(token)
        return good_repo
    monkeypatch.setattr("reporound.service.download", download)
    app_ai.cfg.github_token = "server-token"
    return create_app(app_ai), state


def review(c, target="someone/thing"):
    from tests.test_web import wait
    r = c.post("/api/review", json={"target": target})
    assert r.status_code == 200, r.text
    j = wait(c, r.json()["job"])
    return j, r.json()


def test_each_visitor_sees_only_their_own_work(online):
    api, _ = online
    ana, ben = TestClient(api), TestClient(api)
    j, _ = review(ana)
    rid = j["results"][0]["id"]
    assert "visitor" not in j
    s = ana.post("/api/interviews", json={"review_ids": [rid], "length": "quick", "resume_text": "My private resume"}).json()
    assert [r["id"] for r in ana.get("/api/reviews").json()] == [rid] and ana.get("/api/interviews").json()[0]["id"] == s["id"]
    assert ben.get("/api/reviews").json() == [] and ben.get("/api/interviews").json() == []
    qid = s["questions"][0]["id"]
    for method, path, body in [("GET", "", None), ("GET", "/markdown", None), ("DELETE", "", None), ("POST", "/finish", None),
                               ("POST", "/answer", {"qid": qid, "answer": "x"}), ("POST", "/skip", {"qid": qid}),
                               ("POST", "/self-score", {"qid": qid, "score": 1})]:
        assert ben.request(method, f"/api/interviews/{s['id']}{path}", json=body).status_code == 404, (method, path)
    assert ana.get(f"/api/interviews/{s['id']}").status_code == 200
    assert ben.get(f"/api/reviews/{rid}").status_code == 200  # a shared link to a review of a public repo opens


def test_the_token_of_the_server_never_opens_a_private_repo(online):
    api, state = online
    c = TestClient(api)
    state["private"] = True
    j, _ = review(c)
    assert j["status"] == "error" and "not found" in j["error"] and state["downloads"] == 0
    state["private"] = False
    assert review(c)[0]["status"] == "done" and state["tokens"] == [""]


def test_an_unchanged_repo_is_not_read_again(online):
    api, state = online
    first = review(TestClient(api))[0]["results"][0]["id"]
    ben = TestClient(api)
    assert review(ben)[0]["results"][0]["id"] == first and state["downloads"] == 1
    assert [r["id"] for r in ben.get("/api/reviews").json()] == [first]
    state["pushed"] = "2026-12-24T10:00:00Z"
    assert review(ben)[0]["results"][0]["id"] != first and state["downloads"] == 2


def test_after_the_free_ai_part_the_review_still_works(online):
    api, state = online
    c = TestClient(api)
    notes = []
    for i in range(4):
        state["pushed"] = f"2026-12-0{i + 1}T10:00:00Z"
        j, start = review(c)
        assert j["status"] == "done"
        notes.append(bool(start["note"]))
    assert notes == [False, False, False, True]
    r = c.post("/api/interviews", json={"review_ids": [j["results"][0]["id"]]})
    assert r.status_code == 429 and "own computer" in r.json()["detail"]


def test_budget_is_fresh_the_next_day_and_has_a_total():
    now = [0.0]
    b = public.DailyBudget(2, 3, clock=lambda: now[0])
    assert [b.take("a"), b.take("a"), b.take("a"), b.take("b"), b.take("c")] == [True, True, False, True, False]
    now[0] = 86400
    assert b.take("a")


def test_a_made_up_address_does_not_help(monkeypatch):
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.delenv("REPOROUND_TRUST_PROXY", raising=False)
    fake = httpx.Headers({"x-forwarded-for": "1.2.3.4, 9.9.9.9"})
    assert public.client_ip(fake, "5.5.5.5") == "5.5.5.5"
    monkeypatch.setenv("RENDER", "true")
    assert public.client_ip(fake, "5.5.5.5") == "9.9.9.9"
    assert public.client_ip(httpx.Headers({"x-forwarded-for": "1.2.3.4", "true-client-ip": "8.8.8.8"}), "5.5.5.5") == "8.8.8.8"


def test_only_our_own_cookie_shape_is_accepted():
    assert public.visitor_of({public.COOKIE: "a" * 32}) == ("a" * 32, False)
    for bad in ("", "admin", "A" * 32, "' OR 1=1"):
        assert public.visitor_of({public.COOKIE: bad})[1]


def test_at_home_nothing_changed(app_ai, monkeypatch, good_repo):
    monkeypatch.delenv("REPOROUND_PUBLIC", raising=False)
    c = TestClient(create_app(app_ai))
    assert "set-cookie" not in c.get("/api/reviews").headers and c.get("/api/status").json()["public"] is False


def test_a_finished_review_is_ready_for_every_visitor(online):
    api, _ = online
    c = TestClient(api)
    r = c.get("/api/reviews/example").json()
    assert r["repo"] == "sample/weather-bot" and r["score"] == r["data"]["score"] and r["data"]["findings"]
    assert c.get("/api/reviews/example/markdown").status_code == 200
    assert c.get("/api/reviews").json() == []  # it is not in anybody's own list
    s = c.post("/api/interviews", json={"review_ids": ["example"], "length": "quick"})
    assert s.status_code == 200 and s.json()["questions"]
