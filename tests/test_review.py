"""Repo Review: the checks find real problems and don't punish good repos."""
import io
import tarfile

import pytest

from reporound import github
from reporound.download import safe_extract
from reporound.github import GitHubError, RepoInfo, parse_repo, parse_user
from reporound.report_md import review_markdown
from reporound.review import find_secrets, grade, review
from reporound.scan import scan


def ids(rv):
    return {f.id for f in rv.findings}


def test_bad_repo_findings(bad_repo):
    rv = review(scan(bad_repo), RepoInfo("me", "bad"))
    found = ids(rv)
    for must in ("secrets", "env-committed", "no-tests", "no-ci", "bare-except", "ruff-S608", "ruff-S602", "ruff-B006",
                 "long-funcs", "short-readme", "no-gitignore", "no-license", "no-deps"):
        assert must in found, must
    assert rv.score < 45 and rv.grade in ("D", "F")
    sec = next(f for f in rv.findings if f.id == "secrets")
    assert sec.severity == "high" and sec.where == ["app.py:2"] and "history" in sec.fix
    assert rv.findings[0].severity == "high"  # sorted: most important first
    assert [f.severity for f in rv.findings] == sorted([f.severity for f in rv.findings], key=["high", "medium", "low"].index)


def test_good_repo_scores_high(good_repo):
    rv = review(scan(good_repo), RepoInfo("me", "good", description="d", topics=["x"], pushed_at="2026-12-01T00:00:00Z"))
    assert rv.score >= 90, [(f.id, f.cost) for f in rv.findings]
    assert rv.stats["tests"] == 8 and rv.stats["ci_workflows"] == 1
    assert any("CI runs the tests" in s for s in rv.strengths)
    assert "Has a live demo link" in rv.strengths
    assert all(0 <= c["score"] <= c["max"] for c in rv.categories.values())


def test_placeholder_keys_are_not_secrets(tmp_path):
    from tests.conftest import write
    write(tmp_path, {"a.py": 'KEY = "AIzaXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX"\nTOKEN = "your_token_here"\n',
                     "b.md": "set OPENAI_API_KEY=sk-...your key...\n"})
    assert find_secrets(scan(tmp_path)) == []


def test_tests_folder_not_punished_for_asserts(good_repo):
    rv = review(scan(good_repo), RepoInfo("me", "good"))
    assert not any(f.id.startswith("ruff-S101") for f in rv.findings)


def test_skips_vendor_and_flags_committed_node_modules(tmp_path):
    from tests.conftest import write
    write(tmp_path, {"index.js": "console.log(1)\n", "node_modules/x/index.js": "eval('1')\n", "package.json": "{}"})
    s = scan(tmp_path)
    assert all(not f.path.startswith("node_modules") for f in s.files)
    rv = review(s, RepoInfo("me", "js"))
    assert "junk-dirs" in ids(rv) and "js-eval" not in ids(rv)


def test_js_checks(tmp_path):
    from tests.conftest import write
    write(tmp_path, {"src/app.ts": "const a: any = 1\nlet b = x as any\nfunction f(y: any) {}\nel.innerHTML = userInput\n"
                                    "eval(code)\n", "package.json": '{"dependencies": {"react": "18"}}'})
    found = ids(review(scan(tmp_path), RepoInfo("me", "js")))
    assert {"js-eval", "js-innerhtml", "ts-any"} <= found


def test_markdown_export(bad_repo):
    rv = review(scan(bad_repo), RepoInfo("me", "bad"))
    md = review_markdown({"created": 0, "data": {**rv.to_dict(), "ai": None}})
    assert md.startswith("# Repo Review: me/bad") and "- [ ] **Possible leaked secrets" in md


def test_grade():
    assert [grade(x) for x in (90, 75, 60, 45, 10)] == ["A", "B", "C", "D", "F"]


# ---- GitHub helpers ------------------------------------------------------------
@pytest.mark.parametrize("text,out", [
    ("demo-student/weather-bot", ("demo-student", "weather-bot")),
    ("https://github.com/demo-student/City-Data", ("demo-student", "City-Data")),
    ("github.com/a/b.git", ("a", "b")), ("https://github.com/a/b/tree/main/src", ("a", "b")), ("git@github.com:a/b.git", ("a", "b")),
])
def test_parse_repo(text, out):
    assert parse_repo(text) == out


def test_parse_errors():
    with pytest.raises(GitHubError):
        parse_repo("not a repo")
    assert parse_user("https://github.com/demo-student") == "demo-student"
    with pytest.raises(GitHubError):
        parse_user("a/b/c d")


def test_safe_extract_blocks_traversal_and_links(tmp_path):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        def add(name, data=b"x", type_=tarfile.REGTYPE, link=""):
            ti = tarfile.TarInfo(name)
            ti.type, ti.size, ti.linkname = type_, (len(data) if type_ == tarfile.REGTYPE else 0), link
            tar.addfile(ti, io.BytesIO(data) if type_ == tarfile.REGTYPE else None)
        add("repo-sha/ok.py", b"print(1)")
        add("repo-sha/../../evil.py", b"bad")
        add("repo-sha/link", type_=tarfile.SYMTYPE, link="/etc/passwd")
    dest = tmp_path / "out"
    dest.mkdir()
    safe_extract(buf.getvalue(), dest, 10_000)
    assert (dest / "ok.py").read_text() == "print(1)"
    assert not (tmp_path / "evil.py").exists() and not (dest / "link").exists()
    (tmp_path / "o2").mkdir()
    safe_extract(buf.getvalue(), tmp_path / "o2", 3)  # nothing fits: the name stays, the content does not
    assert (tmp_path / "o2" / "ok.py").stat().st_size == 1


def test_list_repos_and_rate_limit_message():
    import httpx

    def handler(req):
        if "ratelimited" in req.url.path:
            return httpx.Response(403, headers={"x-ratelimit-remaining": "0"}, json={})
        if "ghost" in req.url.path:
            return httpx.Response(404, json={})
        return httpx.Response(200, json=[{"owner": {"login": "me"}, "name": "a", "fork": False, "topics": ["x"], "homepage": "",
                                          "stargazers_count": 3, "pushed_at": "2026-01-01T00:00:00Z"},
                                         {"owner": {"login": "me"}, "name": "forked", "fork": True}])
    c = httpx.Client(base_url=github.API, transport=httpx.MockTransport(handler))
    repos = github.list_repos("me", client=c)
    assert [r.name for r in repos] == ["a"] and repos[0].stars == 3
    with pytest.raises(GitHubError, match="GITHUB_TOKEN"):
        github.list_repos("ratelimited", client=c)
    with pytest.raises(GitHubError, match="not found"):
        github.list_repos("ghost", client=c)
    assert github.repo_info("me", "x", client=httpx.Client(base_url=github.API, transport=httpx.MockTransport(
        lambda r: httpx.Response(500)))).name == "x"  # API trouble → still works with just the name
