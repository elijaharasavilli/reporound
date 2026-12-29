"""The web API end to end (FastAPI test client) and the command line."""
import time

import pytest
from fastapi.testclient import TestClient

from reporound import cli
from reporound.web import create_app


def wait(c, job):
    for _ in range(200):
        j = c.get(f"/api/jobs/{job}").json()
        if j["status"] != "running":
            return j
        time.sleep(0.05)
    raise AssertionError("job did not finish")


@pytest.fixture
def client(app_ai, monkeypatch):
    monkeypatch.delenv("REPOROUND_PUBLIC", raising=False)
    return TestClient(create_app(app_ai))


def test_full_journey(client, good_repo):
    st = client.get("/api/status").json()
    assert st["ai"] and st["local_allowed"] and "Telugu" in st["languages"] and st["rounds"]["fde"] == "Client round (FDE)"
    assert client.get("/").status_code == 200 and "RepoRound" in client.get("/").text
    assert client.get("/static/app.js").status_code == 200

    r = client.post("/api/review", json={"target": str(good_repo)}).json()
    assert r["mode"] == "local"
    j = wait(client, r["job"])
    assert j["status"] == "done", j
    rid = j["results"][0]["id"]
    rev = client.get(f"/api/reviews/{rid}").json()
    assert rev["score"] >= 80 and "digest" not in rev and rev["data"]["ai"]["drawbacks"]
    assert client.get(f"/api/reviews/{rid}/markdown").text.startswith("# Repo Review")
    assert client.get("/api/reviews").json()[0]["id"] == rid

    s = client.post("/api/interviews", json={"review_ids": [rid], "round": "mixed", "length": "quick", "language": "Telugu"}).json()
    assert all("ideal" not in q for q in s["questions"])  # no peeking at the checklist
    q = s["questions"][0]
    s = client.post(f"/api/interviews/{s['id']}/answer", json={"qid": q["id"], "answer": "items() returns JSON", "seconds": 9}).json()
    assert s["questions"][0]["eval"]["score"] == 5 and "ideal" in s["questions"][0]
    assert s["questions"][1]["kind_label"] == "Follow-up"
    s = client.post(f"/api/interviews/{s['id']}/skip", json={"qid": s["questions"][1]["id"]}).json()
    s = client.post(f"/api/interviews/{s['id']}/finish").json()
    assert s["status"] == "done" and s["report"]["verdict"] == "Lean hire"
    assert "Telugu" in s["language"]
    assert client.get(f"/api/interviews/{s['id']}/markdown").text.startswith("# Mock interview")
    assert client.get("/api/interviews").json()[0]["overall"] == s["report"]["overall"]
    assert client.delete(f"/api/interviews/{s['id']}").json() == {"ok": True}


def test_errors_are_readable(client):
    assert "not found" in client.get("/api/jobs/nope").json()["detail"].lower()
    assert client.post("/api/review", json={"target": "a/b/c d e"}).status_code == 400
    assert client.post("/api/interviews", json={"review_ids": ["missing"]}).json()["detail"].startswith("Review at least")
    r = client.post("/api/resume", files={"file": ("cv.txt", b"too short")})
    assert r.status_code == 400


def test_resume_text_upload(client):
    text = b"Demo Student. Skills: Python, FastAPI, React, Docker. Built a weather bot with 94 tests and a live demo."
    assert client.post("/api/resume", files={"file": ("cv.txt", text)}).json()["text"].startswith("Demo")


def test_public_mode_blocks_local_folders(app_noai, monkeypatch, good_repo):
    monkeypatch.setenv("REPOROUND_PUBLIC", "1")
    c = TestClient(create_app(app_noai))
    assert c.get("/api/status").json()["local_allowed"] is False
    r = c.post("/api/review", json={"target": str(good_repo), "mode": "local"})
    assert r.status_code == 400 and "own computer" in r.json()["detail"]


def test_rate_limit(app_noai, monkeypatch):
    monkeypatch.setenv("REPOROUND_RATE_PER_MIN", "2")
    c = TestClient(create_app(app_noai))
    codes = [c.post("/api/interviews/x/finish").status_code for _ in range(3)]
    assert codes[-1] == 429


def test_cli_review_local(good_repo, bad_repo, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("REPOROUND_DATA", str(tmp_path / "d"))
    for k in ("GEMINI_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("reporound.config.load_dotenv", lambda *a, **k: None)
    assert cli.main(["review", str(good_repo), "--no-ai"]) == 0
    out = capsys.readouterr().out
    assert "/100" in out and "Fix list" in out
    assert cli.main(["review", str(bad_repo), "--no-ai", "--fail-under", "70"]) == 1
    assert cli.main(["review", str(bad_repo), "--no-ai", "--md"]) == 0
    assert "# Repo Review" in capsys.readouterr().out


def test_every_font_and_file_the_page_loads_is_served(client):
    import re
    css = client.get("/static/style.css").text
    html = client.get("/").text
    fonts = re.findall(r"url\((fonts/[^)]+\.woff2)\)", css)
    assert len(fonts) >= 6
    for f in fonts:
        assert client.get(f"/static/{f}").status_code == 200, f
    for ref in re.findall(r'(?:href|src)="(/static/[^"]+)"', html):
        assert client.get(ref).status_code == 200, ref
    lic = client.get("/static/fonts/OFL-LICENSES.txt").text
    for name in ("Fraunces", "Inter", "Caveat", "JetBrains Mono"):
        assert name in lic
