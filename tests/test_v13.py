"""1.3: fewer false alarms, neutral examples, and more repos in one profile review."""
import io
import re
import subprocess
import tarfile
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from reporound import download, github, public
from reporound.github import GitHubError, RepoInfo, _check
from reporound.review import review
from reporound.scan import scan
from reporound.verify import used_after_all
from reporound.web import create_app
from tests.conftest import write

ROOT = Path(__file__).resolve().parent.parent
INFO = RepoInfo(owner="o", name="r")


def ids(root) -> set[str]:
    return {f.id for f in review(scan(root), INFO).findings}


def test_sample_data_and_demo_passwords_are_no_security_problem(tmp_path):
    root = write(tmp_path / "r", {
        "evals/run.py": "import random\nx = random.random()\nlogin(password='officer-123')\n",
        "app/world.py": "import random\nrnd = random.Random(7)\n",
        "app/setup.py": "def fill(password: str = 'clinic-demo-1'):\n    return password\n"})
    assert not {i for i in ids(root) if i.startswith("ruff-S")}


def test_real_ones_are_still_found(tmp_path):
    root = write(tmp_path / "r", {
        "app/login.py": "import random\ncode = random.randint(1000, 9999)\nseeded = random.Random()\nconnect(password='Tr0ub4dor3')\n"})
    assert {"ruff-S311", "ruff-S106"} <= ids(root)


@pytest.mark.parametrize("head", ["/*! three.js r180 */", "/**\n * @license\n * Copyright three.js authors\n */",
                                  "(function webpackUniversalModuleDefinition(root, factory) {"])
def test_a_library_in_the_repo_is_not_your_code(tmp_path, head):
    root = write(tmp_path / "r", {"web/lib.js": head + "\n" + "var a = 1\n" * 3000, "web/app.js": "const b = 2\n"})
    s = scan(root)
    assert s.generated == ["web/lib.js"] and s.total_lines < 5 and "big-files" not in ids(root)


def test_a_plain_website_needs_no_package_file(tmp_path):
    site = {"index.html": "<script type=module src=app.js></script>", "app.js": 'import { x } from "./x.js";\nx();\n',
            "x.js": "export const x = () => 1;\n", "tests/x.test.js": 'import test from "node:test";\n'}
    assert "no-deps" not in ids(write(tmp_path / "a", site))
    assert "no-deps" in ids(write(tmp_path / "b", site | {"app.js": 'import React from "react";\n'}))


def test_never_used_is_checked_by_looking():
    code = "import os\nMAX_SIZE = 20\n\n\ndef load(f):\n    if f.size > MAX_SIZE:\n        return None\n"
    assert "line 6" in used_after_all({"title": "MAX_SIZE constant defined but never enforced"}, code)
    assert not used_after_all({"title": "MAX_SIZE constant defined but never enforced"}, "MAX_SIZE = 20  # MAX_SIZE\n")
    assert not used_after_all({"title": "MAX_SIZE is too big"}, code)


def test_online_limit_can_be_changed(monkeypatch):
    monkeypatch.delenv("REPOROUND_PROFILE_LIMIT", raising=False)
    assert public.profile_limit() == 15
    monkeypatch.setenv("REPOROUND_PROFILE_LIMIT", "8")
    assert public.profile_limit() == 8


def test_profile_says_which_repos_were_left_out(app_noai, good_repo, monkeypatch):
    names = [f"r{i}" for i in range(5)]
    monkeypatch.setattr("reporound.github.list_repos", lambda *a, **k: [RepoInfo(owner="o", name=n) for n in names])
    monkeypatch.setattr(app_noai, "review_repo", lambda ref, *a, **k: app_noai.review_local(str(good_repo), False))
    job = {"id": "x", "kind": "user", "status": "running", "done": 0, "total": 1, "current": "", "results": [], "error": "", "visitor": ""}
    app_noai._run_job(job, "user", {"user": "o", "limit": 3})
    assert job["status"] == "done" and len(job["results"]) == 3 and job["left_out"] == ["o/r3", "o/r4"]


def test_github_limit_message_fits_who_reads_it(monkeypatch):
    class Full:
        status_code, headers = 403, {"x-ratelimit-remaining": "0"}

    monkeypatch.setenv("REPOROUND_PUBLIC", "1")
    with pytest.raises(GitHubError, match="You did nothing wrong"):
        _check(Full, "x")
    monkeypatch.delenv("REPOROUND_PUBLIC")
    with pytest.raises(GitHubError, match="GITHUB_TOKEN"):
        _check(Full, "x")


def test_examples_name_nobody():
    app = "".join((ROOT / "reporound" / "static" / f).read_text(encoding="utf-8") for f in ("app.js", "art.js", "index.html"))
    app += (ROOT / "reporound" / "example.json").read_text(encoding="utf-8")
    assert set(re.findall(r"elijaharasavilli(?:/[\w-]+)?", app)) <= {"elijaharasavilli/reporound"}


def test_a_written_reason_is_counted_and_shown(tmp_path):
    line = "box.innerHTML = page(data);"
    bare = write(tmp_path / "a", {"app.js": line + "\n"})
    lazy = write(tmp_path / "b", {"app.js": line + "  // reporound: ok, fine\n"})
    told = write(tmp_path / "c", {"app.js": "// reporound: ok, every value goes through esc()\n" + line + "\nother." + line[4:] + "\n"})
    assert "js-innerhtml" in ids(bare) and "js-innerhtml" in ids(lazy)
    found = review(scan(told), INFO)
    assert [f.where for f in found.findings if f.id == "js-innerhtml"] == [["app.js:3"]]
    assert any("1 warning(s) checked by the author" in s for s in found.strengths)


def test_an_import_map_is_no_package(tmp_path):
    site = {"index.html": '<script type="importmap">{"imports":{"three":"./js/three.js"}}</script>', "js/a.js": 'import * as T from "three";\n'}
    assert "no-deps" not in ids(write(tmp_path / "r", site))


# ------------------------------------------------------------------ 1.3.1
def _github(seen, limit_left="50"):
    """A GitHub that refuses every token but answers without one."""
    def answer(request):
        token = "authorization" in request.headers
        seen.append(token)
        if token:
            return httpx.Response(401, json={"message": "Bad credentials"})
        if limit_left == "0":
            return httpx.Response(403, json={}, headers={"x-ratelimit-remaining": "0"})
        return httpx.Response(200, json=[{"owner": {"login": "o"}, "name": n} for n in ("app", "O")])
    return httpx.Client(base_url="https://api.test", headers={"Authorization": "Bearer old"}, transport=httpx.MockTransport(answer))


@pytest.fixture
def fresh_token(monkeypatch):
    monkeypatch.setitem(github.TOKEN, "refused", False)


def test_a_refused_token_does_not_stop_the_review(fresh_token):
    seen = []
    repos = github.list_repos("o", "old", client=_github(seen))
    assert [r.name for r in repos] == ["app", "O"] and seen == [True, False] and github.TOKEN["refused"]


def test_a_refused_token_is_named_when_the_limit_is_used_up(fresh_token, monkeypatch):
    monkeypatch.delenv("REPOROUND_PUBLIC", raising=False)
    with pytest.raises(GitHubError, match="refused your GITHUB_TOKEN"):
        github.list_repos("o", "old", client=_github([], "0"))


def test_the_profile_page_is_no_project(app_noai, good_repo, monkeypatch):
    monkeypatch.setattr("reporound.github.list_repos", lambda *a, **k: [RepoInfo(owner="Ana", name=n) for n in ("ana", "app")])
    asked = []
    monkeypatch.setattr(app_noai, "review_repo", lambda ref, *a, **k: asked.append(ref) or app_noai.review_local(str(good_repo), False))
    job = {"results": [], "done": 0}
    app_noai._run_job(job, "user", {"user": "ana"})
    assert asked == ["Ana/app"] and job["left_out"] == []


def test_a_profile_page_alone_is_judged_by_its_readme(tmp_path):
    root = write(tmp_path / "p", {"README.md": "Hi, I'm Ana. ![me](me.jpg)\n"})
    page = review(scan(root), RepoInfo(owner="Ana", name="ana", pushed_at="2026-12-01T10:00:00Z"))
    assert page.score == 100 and not page.findings and "profile page" in page.strengths[0]
    bare = review(scan(write(tmp_path / "q", {"README.md": "Hi\n"})), RepoInfo(owner="Ana", name="ana"))
    assert [f.id for f in bare.findings] == ["no-visuals"] and bare.score < 100


def test_browsers_ask_for_newer_files(app_noai):
    c = TestClient(create_app(app_noai))
    assert c.get("/static/app.js").headers["cache-control"] == "no-cache"
    assert c.get("/api/status").json()["token_refused"] in (True, False)


# ------------------------------------------------------------------ big repos
def _big_repo(folder):
    write(folder, {"app.py": "print('hi')\n", "web/node_modules/a/i.js": "x\n" * 50, "web/node_modules/b/i.js": "y\n", "odd name [1].py": "z = 1\n"})
    (folder / "demo.mp4").write_bytes(b"v" * 3_000_000)
    (folder / "logo.png").write_bytes(b"p" * 5_000)
    (folder / "dump.json").write_bytes(b"[" + b"1," * 900_000 + b"1]")
    return folder


def _looks_right(dest):
    assert (dest / "app.py").read_text().strip() == "print('hi')" and (dest / "odd name [1].py").exists()
    assert (dest / "logo.png").stat().st_size == 1  # only its name is needed
    s = scan(dest)
    assert {p for p, _ in s.big_files} == {"demo.mp4", "dump.json"} and s.skipped_dirs == ["web/node_modules"]
    assert not (dest / "web/node_modules/b").exists()
    assert [f.path for f in s.code_files] == ["app.py", "odd name [1].py"]


def test_a_big_repo_is_read_without_its_videos_and_data(tmp_path, monkeypatch):
    source = _big_repo(tmp_path / "src")
    git = ["git", "-C", str(source), "-c", "user.name=a", "-c", "user.email=a@b.c", "-c", "core.autocrlf=false"]
    subprocess.run(["git", "init", "-q", str(source)], check=True)
    subprocess.run([*git, "config", "uploadpack.allowFilter", "true"], check=True)
    subprocess.run([*git, "add", "-A", "-f"], check=True)
    subprocess.run([*git, "commit", "-qm", "x"], check=True)
    real = download._run_git

    def local(args, *a, **k):  # the same command, only the address is a folder on this computer
        args = [source.as_uri() if x.startswith("https://github.com/") else x for x in args]
        monkeypatch.setenv("GIT_CONFIG_COUNT", "0")
        return real(["-c", "protocol.file.allow=always", *args], *a, **k)

    monkeypatch.setattr(download, "_run_git", local)
    _looks_right(download.download("o", "r", tmp_path / "out", max_mb=1))
    assert not (tmp_path / "out" / ".git").exists()


def test_the_tarball_leaves_the_same_things_out(tmp_path):
    source, buf = _big_repo(tmp_path / "src"), io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        tar.add(source, arcname="r-sha")
    (tmp_path / "out").mkdir()
    download.safe_extract(buf.getvalue(), tmp_path / "out", 1_000_000)
    _looks_right(tmp_path / "out")


def test_a_huge_repo_is_reviewed_in_part_and_says_so(tmp_path):
    keep, rest = download.within_budget([("docs/a/long.md", 50), ("src/deep/app.py", 40), ("README.md", 10), ("main.py", 10)], 70)
    assert keep == ["README.md", "main.py", "src/deep/app.py"] and rest == ["docs/a/long.md"]
    (tmp_path / "r").mkdir()
    download._StandIns(tmp_path / "r").not_read(rest)
    s = scan(tmp_path / "r")
    assert s.not_read == 1 and s.all_paths == ["docs/a/long.md"]
    assert any("1 files" in g and "not read" in g for g in review(s, INFO).strengths)
