"""Shared test helpers: fixture repos written to a temp folder, and a fake AI that speaks the OpenAI API."""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from reporound.config import Provider, Settings
from reporound.llm import AI
from reporound.service import App
from reporound.store import Store

FAKE_GOOGLE_KEY = "AIza" + "Sy" + "D3kq9Xw2mL7pQ8rT5vB1nC6hJ4gF0aE2iZ"  # shaped like a real key, built in pieces


def write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root


BAD = {
    "app.py": f'''import os, sqlite3, subprocess
API_KEY = "{FAKE_GOOGLE_KEY}"
DB = os.environ.get("DATABASE_URL")


def get_user(name):
    con = sqlite3.connect("x.db")
    return con.execute(f"SELECT * FROM users WHERE name = '{{name}}'").fetchall()


def run(cmd):
    try:
        return subprocess.run(cmd, shell=True)
    except:
        pass


def add(item, items=[]):
    items.append(item)
    return items
''' + "\n".join(f"def step_{i}(x):\n    return x + {i}\n" for i in range(3)) + "\n\ndef huge(x):\n" + "".join(f"    x = x + {i}\n" for i in range(80)) + "    return x\n",
    ".env": "API_KEY=supersecretvalue123\n",
    "README.md": "# my project\n",
}

GOOD = {
    "README.md": "# Good project\n\nA tool that does useful things for students. " + "It explains things clearly. " * 40 +
                 "\n\n## Features\n- fast\n\n## Tech stack\nPython, FastAPI\n\n## Getting started\n```\npip install -r requirements.txt\n```\n\n"
                 "## Usage\nRun it.\n\n![screenshot](docs/screen.png)\n\nLive: https://good.onrender.com\n",
    "LICENSE": "MIT License\n",
    ".gitignore": ".env\n__pycache__/\n",
    ".env.example": "API_KEY=\n",
    "requirements.txt": "fastapi>=0.110\nhttpx>=0.27\n",
    "app/main.py": '''"""Main API."""
import os

from fastapi import FastAPI

app = FastAPI()
KEY = os.environ.get("API_KEY", "")


@app.get("/api/items")
def items():
    return [{"id": 1}]


def add(a: int, b: int) -> int:
    return a + b
''',
    "tests/test_main.py": "from app.main import add\n\n\n" + "\n\n".join(f"def test_add_{i}():\n    assert add({i}, 1) == {i + 1}" for i in range(8)) + "\n",
    ".github/workflows/ci.yml": "name: CI\non: [push]\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n      - run: pytest -q\n",
}


@pytest.fixture
def bad_repo(tmp_path):
    return write(tmp_path / "bad", BAD)


@pytest.fixture
def good_repo(tmp_path):
    return write(tmp_path / "good", GOOD)


# ------------------------------------------------------------------ fake AI
class FakeAI:
    """Answers like Gemini would, based on which prompt it receives. Records every call."""

    def __init__(self):
        self.calls: list[dict] = []
        self.fail_models: dict[str, int] = {}  # model → status code to return
        self.score = 5
        self.followup = "Which exact function handles that, and what happens if it times out?"
        self.checks: list | None = None  # answers for the second check pass (None = the check fails)
        self.evidence = ""  # code the fake reviewer quotes for its first claim

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.calls.append(body)
        if body["model"] in self.fail_models:
            return httpx.Response(self.fail_models[body["model"]], json={"error": "nope"}, headers={"retry-after": "1"})
        system = body["messages"][0]["content"]
        user = body["messages"][1]["content"]
        if "Write interview questions" in system:
            n = int(user.split("Write exactly ")[1].split(" ")[0])
            kinds = user.split("order of kinds: ")[1].split(".")[0].split(", ")
            data = {"questions": [{"kind": kinds[i], "repo": "local/good", "text": f"In app/main.py, why does items() return a list? ({i})",
                                   "why": "data flow", "ideal": ["names items()", "explains JSON", "mentions FastAPI"]} for i in range(n)]}
        elif "Score the candidate" in system:
            data = {"score": self.score, "verdict": "Basic but vague", "feedback": "You named the file. Add the function name.",
                    "good": ["named the file"], "missing": ["function name"], "model_answer": "items() in app/main.py returns a list...",
                    "followup": self.followup if "followup: if" in system else ""}
        elif "final debrief" in system:
            data = {"technical": 6, "communication": 7, "problem_solving": 5, "ownership": 6, "verdict": "Lean hire",
                    "summary": "Knows the code, needs more depth.", "strengths": ["clear"], "improve": ["name functions"],
                    "study_plan": [{"topic": "Error handling", "why": "vague", "practice": "add timeouts"}]}
        elif "double-check another reviewer's claims" in system:
            data = {"checks": self.checks} if self.checks is not None else {}
        elif "reviewing a student's GitHub repo" in system:
            data = {"verdict": "Solid start.", "drawbacks": [{"title": "No input validation", "file": "app/main.py", "evidence": self.evidence, "severity": "medium",
                                                              "why": "x", "fix": "y"},
                                                             {"title": "Made up", "file": "nowhere.py", "severity": "low", "why": "x", "fix": "y"}],
                    "missing": ["auth"], "interview_questions": ["Why FastAPI?"], "best_part": "Clean API"}
        else:
            data = {}
        return httpx.Response(200, json={"choices": [{"message": {"content": "```json\n" + json.dumps(data) + "\n```"}}]})


def ai_settings(tmp_path: Path) -> Settings:
    return Settings(providers=[Provider("gemini", "https://fake.test/v1", "k", ["m1", "m2"]),
                               Provider("groq", "https://fake2.test/v1", "k2", ["g1"])], data_dir=tmp_path / "data")


@pytest.fixture
def fake_ai():
    return FakeAI()


@pytest.fixture
def app_ai(tmp_path, fake_ai):
    cfg = ai_settings(tmp_path)
    return App(cfg, AI(cfg, transport=httpx.MockTransport(fake_ai)), Store(cfg.data_dir / "t.db"))


@pytest.fixture
def app_noai(tmp_path):
    cfg = Settings(providers=[], data_dir=tmp_path / "data")
    return App(cfg, AI(cfg), Store(cfg.data_dir / "t.db"))
