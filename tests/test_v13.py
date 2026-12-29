"""1.3: fewer false alarms, neutral examples, and more repos in one profile review."""
import re
from pathlib import Path

import pytest

from reporound import public
from reporound.github import GitHubError, RepoInfo, _check
from reporound.review import review
from reporound.scan import scan
from reporound.verify import used_after_all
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
