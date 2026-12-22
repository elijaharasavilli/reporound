"""RepoRound 1.0: fix prompts, comparing two reviews, the GitHub Action, and the command line for both."""
from pathlib import Path

from fastapi.testclient import TestClient

from reporound import cli
from reporound.compare import compare, compare_markdown
from reporound.prompts import finding_prompt, prompts_markdown, review_prompts
from reporound.web import create_app

from .conftest import FAKE_GOOGLE_KEY

ROOT = Path(__file__).resolve().parent.parent


def test_fix_prompt_names_the_place_and_the_check(app_noai, bad_repo):
    r = app_noai.review_local(str(bad_repo), use_ai=False)
    saved = app_noai.store.review(r["id"])
    p = review_prompts(saved)
    assert len(p["findings"]) == len(saved["data"]["findings"]) > 3
    secret = next(f for f in saved["data"]["findings"] if f["id"] == "secrets")
    text = finding_prompt(saved["data"]["repo"], secret, local=True)
    assert "app.py:2" in text and "reporound review . --no-ai" in text and "Do not print" in text
    assert FAKE_GOOGLE_KEY not in prompts_markdown(saved)  # a prompt never repeats the leaked key
    md = prompts_markdown(saved)
    assert md.startswith("# Fix prompts: ") and md.count("```text") == len(p["findings"]) - len(p["manual"])


def test_github_repo_prompt_uses_the_repo_name():
    f = {"id": "no-tests", "category": "Testing & CI", "severity": "high", "title": "No tests", "detail": "d", "fix": "x", "where": []}
    text = finding_prompt("elijaharasavilli/autoreel-ai", f)
    assert "reporound review elijaharasavilli/autoreel-ai --no-ai" in text and "Do not print" not in text


def test_compare_after_fixing(app_noai, bad_repo):
    first = app_noai.review_local(str(bad_repo), use_ai=False)
    assert app_noai.compare_with_previous(first["id"]) is None  # first review: nothing to compare
    (bad_repo / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    second = app_noai.review_local(str(bad_repo), use_ai=False)
    c = app_noai.compare_with_previous(second["id"])
    assert c["from_id"] == first["id"] and c["to_id"] == second["id"]
    assert c["delta"] == second["score"] - first["score"] > 0
    assert any(f["id"] == "secrets" for f in c["fixed"]) and not any(f["id"] == "secrets" for f in c["still"])
    assert c["categories"]["Security"]["delta"] > 0
    md = compare_markdown(c)
    assert "## Fixed" in md and "→" in md.splitlines()[0]


def test_compare_lists_new_problems():
    base = {"repo": "a/b", "categories": {"Security": {"score": 25, "max": 25}}, "findings": []}
    worse = {**base, "categories": {"Security": {"score": 10, "max": 25}},
             "findings": [{"id": "secrets", "title": "Leaked key", "severity": "high", "category": "Security"}]}
    c = compare({"id": "1", "created": 1, "score": 90, "data": base}, {"id": "2", "created": 2, "score": 70, "data": worse})
    assert c["delta"] == -20 and [f["id"] for f in c["new"]] == ["secrets"] and not c["fixed"]


def test_web_prompts_and_compare(app_ai, bad_repo, monkeypatch):
    monkeypatch.delenv("REPOROUND_PUBLIC", raising=False)
    client = TestClient(create_app(app_ai))
    first = app_ai.review_local(str(bad_repo), use_ai=True)
    p = client.get(f"/api/reviews/{first['id']}/prompts").json()
    assert p["findings"] and p["drawbacks"]  # the fake AI returns drawbacks too
    assert "confirm it is real" in p["drawbacks"][0]
    assert client.get(f"/api/reviews/{first['id']}/prompts.md").text.startswith("# Fix prompts")
    assert client.get(f"/api/reviews/{first['id']}/compare").json() == {"first": True}
    assert client.get(f"/api/reviews/{first['id']}/compare.md").status_code == 404
    second = app_ai.review_local(str(bad_repo), use_ai=False)
    c = client.get(f"/api/reviews/{second['id']}/compare").json()
    assert c["from_id"] == first["id"] and "still" in c
    assert client.get("/api/reviews/nope/prompts").status_code == 404
    assert client.get("/api/reviews/nope/compare").status_code == 400


def test_cli_prompts_and_changes(bad_repo, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("REPOROUND_DATA", str(tmp_path / "data"))
    for k in ("GEMINI_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("reporound.config.load_dotenv", lambda path=None: None)
    assert cli.main(["review", str(bad_repo), "--no-ai", "--prompts"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# Fix prompts") and "How to fix:" in out
    (bad_repo / "app.py").write_text("x = 1\n", encoding="utf-8")
    assert cli.main(["review", str(bad_repo), "--no-ai"]) == 0
    out = capsys.readouterr().out
    assert "Since the last review" in out and "fixed:" in out


def test_action_file_is_safe():
    text = (ROOT / "action.yml").read_text(encoding="utf-8")
    run_lines = text.split("run: |", 1)[1]
    assert "${{ inputs." not in run_lines  # inputs only reach the script through env variables
    assert "--fail-under" in run_lines and "GITHUB_STEP_SUMMARY" in run_lines


# ---------------------------------------------------------------- 1.0.1: fewer false alarms (found on real repos)
def _scan_review(root):
    from reporound.github import RepoInfo
    from reporound.review import review
    from reporound.scan import scan
    return review(scan(root, 4000), RepoInfo(owner="local", name=root.name))


def test_not_keys(tmp_path):
    from reporound.review import find_secrets
    from reporound.scan import scan
    from .conftest import write
    root = write(tmp_path / "r", {
        "README.md": "| [Ask India's Data](#ask-indias-data-a-question-answering-app) | 93 |\n",
        ".env.example": "# On the cloud: postgresql://user:password@host/db?sslmode=require\n"
                        "DATABASE_URL=postgresql://postgres:<your-password>@db.example.com/app\n",
        "app.py": "x = 1\n",
    })
    assert find_secrets(scan(root, 4000)) == []
    real = "sk-proj-" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
    db = "postgresql://" + "admin:" + "Xk92hfQ7" + "@prod.neon.tech/app"  # built in pieces, like FAKE_GOOGLE_KEY
    root2 = write(tmp_path / "r2", {"cfg.py": f'KEY = "{real}"\nDB = "{db}"\n'})
    kinds = {k for k, _ in find_secrets(scan(root2, 4000))}
    assert kinds == {"OpenAI API key", "Database URL with password"}


def test_url_constant_is_not_a_password(tmp_path):
    from .conftest import write
    root = write(tmp_path / "r", {"yt.py": 'TOKEN_URL = "https://oauth2.googleapis.com/token"\nPASSWORD = "hunter2hunter2"\n'})
    ids = {f.id for f in _scan_review(root).findings}
    assert "ruff-S105" in ids  # the real one is still caught
    rv = _scan_review(root)
    s105 = next(f for f in rv.findings if f.id == "ruff-S105")
    assert all("yt.py:2" in w for w in s105.where)  # only PASSWORD, not TOKEN_URL


def test_showcase_repo_is_judged_fairly(tmp_path):
    from .conftest import write
    root = write(tmp_path / "show", {"README.md": "# PathFinder\n\n![demo](demo.png)\n\nLive: https://x.vercel.app\n"})
    rv = _scan_review(root)
    assert rv.categories["Code quality"]["skipped"] and rv.categories["Testing & CI"]["skipped"]
    ids = {f.id for f in rv.findings}
    assert "no-code" in ids and "no-tests" not in ids and "no-ci" not in ids
    counted = [c for c in rv.categories.values() if not c.get("skipped")]
    assert rv.score == min(69, round(100 * sum(c["score"] for c in counted) / sum(c["max"] for c in counted)))
    assert rv.grade in ("C", "D", "F")  # a repo with no code can't look like a strong code repo


def test_stack_comes_from_files_not_words(tmp_path):
    from reporound.digest import detect_stack
    from reporound.scan import scan
    from .conftest import write
    root = write(tmp_path / "r", {"rules.py": 'LANGS = {"Java": r"\\.java", "C++": r"\\.cpp", "TypeScript": r"\\.ts"}\n'})
    stack = detect_stack(scan(root, 4000))
    assert "Python" in stack and "Java" not in stack and "C++" not in stack


def test_github_settings_get_steps_not_prompts():
    f = {"id": "no-topics", "category": "Recruiter appeal", "severity": "low", "title": "No topics on GitHub",
         "detail": "d", "fix": "Add topics in About.", "where": []}
    text = finding_prompt("a/b", f)
    assert text.startswith("Do this yourself on GitHub") and "Rules:" not in text
    dup = {"id": "duplicates", "category": "Code quality", "severity": "low", "title": "Copy-pasted code", "detail": "d",
           "fix": "f", "where": ["core.py:23 = bot.py:31"]}
    assert "core.py:23 (same code as bot.py:31)" in finding_prompt("a/b", dup)


def test_same_long_import_list_is_not_copy_paste(tmp_path):
    from reporound.review import duplicates
    from reporound.scan import scan

    names = "".join(f"    Name{i},\n" for i in range(12))
    (tmp_path / "a.py").write_text(f"from .things import (\n{names})\n\n\ndef a():\n    return 1\n")
    (tmp_path / "b.py").write_text(f"from .things import (\n{names})\n\n\ndef b():\n    return 2\n")
    (tmp_path / "c.js").write_text("import {\n" + "".join(f"  thing{i},\n" for i in range(12)) + "} from './x';\n")
    (tmp_path / "d.js").write_text("import {\n" + "".join(f"  thing{i},\n" for i in range(12)) + "} from './x';\n")
    assert duplicates(scan(tmp_path)) == []


def test_real_copy_paste_is_still_found(tmp_path):
    from reporound.review import duplicates
    from reporound.scan import scan

    body = "".join(f"    total = total + step_{i}(value)\n" for i in range(10))
    for name in ("a", "b"):
        (tmp_path / f"{name}.py").write_text(f"from .x import (\n    one,\n)\n\n\ndef {name}(value):\n    total = 0\n{body}    return total\n")
    found = duplicates(scan(tmp_path))
    assert len(found) == 1 and found[0][0].startswith("a.py") and found[0][1].startswith("b.py")


# ---------------------------------------------------------------- 1.0.2: JavaScript repos (found on pathfinder-students)
def test_bun_test_counts_as_ci_tests(tmp_path):
    from .conftest import write
    wf = "jobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n      - run: bun install\n      - run: bun run test\n"
    root = write(tmp_path / "r", {".github/workflows/t.yml": wf, "src/a.test.ts": "test('x', () => {})\n", "src/a.ts": "export const a = 1\n"})
    assert "ci-no-tests" not in {f.id for f in _scan_review(root).findings}


def test_generated_files_are_not_checked(tmp_path):
    from reporound.scan import scan
    from .conftest import write
    gen = "// This file was automatically generated by TanStack Router.\n" + "const x: any = 1\n" * 700
    root = write(tmp_path / "r", {"src/routeTree.gen.ts": gen, "src/other.ts": "/* @generated */\n" + "let y: any\n" * 700,
                                  "src/app.ts": "export const ok = 1\n"})
    s = scan(root, 4000)
    assert sorted(s.generated) == ["src/other.ts", "src/routeTree.gen.ts"]
    assert [f.path for f in s.files] == ["src/app.ts"]
    ids = {f.id for f in _scan_review(root).findings}
    assert not {i for i in ids if i.startswith(("big-file", "ts-any", "js-", "dup"))}


def test_firebase_web_config_is_not_a_leak_but_other_google_keys_are(tmp_path):
    from reporound.review import find_secrets
    from reporound.scan import scan
    from .conftest import write
    key = "AIza" + "SyCvSEmp8Jure0Ot64D7Bt7g1EM027grENo"
    web = f'const firebaseConfig = {{\n  apiKey: "{key}",\n  authDomain: "demo-app.firebaseapp.com",\n}};\n'
    root = write(tmp_path / "r", {"src/firebase.ts": web})
    assert find_secrets(scan(root, 4000)) == []
    root2 = write(tmp_path / "r2", {"ai.py": f'GEMINI_KEY = "{key}"\n'})
    assert [k for k, _ in find_secrets(scan(root2, 4000))] == ["Google / Gemini API key"]


def test_review_says_which_reporound_made_it(app_noai, good_repo):
    from reporound import __version__
    from reporound.report_md import review_markdown
    r = app_noai.review_local(str(good_repo), use_ai=False)
    assert r["data"]["version"] == __version__
    md = review_markdown({"created": 0, "data": r["data"]})
    assert md.rstrip().endswith(f"_Made with RepoRound {__version__}_")


# ---------------------------------------------------------------- 1.0.4: a demo video counts for apps that can't run on a website
def test_demo_video_counts_as_the_demo(tmp_path):
    from .conftest import write
    readme = "# Bot\n\nTurns videos into Reels.\n\n## Demo video\n\nhttps://github.com/user-attachments/assets/1a2b3c4d-0000-1111-2222-333344445555\n"
    rv = _scan_review(write(tmp_path / "v", {"README.md": readme, "app.py": "x = 1\n"}))
    assert "no-live-demo" not in {f.id for f in rv.findings}
    assert "Has a demo video in the README" in rv.strengths
    rv2 = _scan_review(write(tmp_path / "n", {"README.md": "# Bot\n\nTurns videos into Reels.\n", "app.py": "x = 1\n"}))
    assert "no-live-demo" in {f.id for f in rv2.findings}


# ---------------------------------------------------------------- 1.0.4: second check of the AI reviewer's claims
def test_check_finds_the_quoted_code():
    from reporound.verify import excerpt, find_line
    code = "import json\n\n\ndef save(path, data):\n    tmp = path + '.part'\n    write(tmp, data)\n    replace(tmp, path)\n"
    assert find_line(code, "    tmp = path + '.part'") == 4
    assert find_line(code, "lock = FileLock(path)") is None
    shown, found = excerpt(code, "replace(tmp, path)")
    assert found and "7:     replace(tmp, path)" in shown
    shown, found = excerpt(code, "nothing like this", function="save")
    assert not found and "4: def save(path, data):" in shown


def test_false_ai_claims_are_removed(app_ai, good_repo, fake_ai):
    fake_ai.checks = [{"n": 1, "verdict": "false", "why": "items() already checks the input on line 5."}]
    ai = app_ai.review_local(str(good_repo))["data"]["ai"]
    assert ai["checked"] is True
    assert [x["title"] for x in ai["dropped"]] == ["No input validation"]
    assert [x["title"] for x in ai["drawbacks"]] == ["Made up"]  # its file doesn't exist, so it can't be checked
    assert ai["drawbacks"][0]["check"] == "unsure"
    assert "evidence" not in ai["drawbacks"][0]


def test_real_claims_stay_and_say_so(app_ai, good_repo, fake_ai):
    from reporound.report_md import review_markdown
    fake_ai.checks = [{"n": 1, "verdict": "real", "why": "items() takes any input."}]
    r = app_ai.review_local(str(good_repo))
    first = r["data"]["ai"]["drawbacks"][0]
    # The fake reviewer quoted no code, so even a 'real' answer stays a maybe.
    assert first["title"] == "No input validation" and first["check"] == "unsure"
    assert "Not proven by the code" in review_markdown({"created": 0, "data": r["data"]})


def test_when_the_check_fails_nothing_is_hidden(app_ai, good_repo, fake_ai):
    fake_ai.checks = None
    ai = app_ai.review_local(str(good_repo))["data"]["ai"]
    assert ai["checked"] is False and not ai["dropped"]
    assert {x["title"] for x in ai["drawbacks"]} == {"No input validation", "Made up"}


def test_real_claim_with_real_quoted_code_is_marked_checked(app_ai, good_repo, fake_ai):
    fake_ai.evidence = "    return [{\"id\": 1}]"
    fake_ai.checks = [{"n": 1, "verdict": "real", "why": "items() returns data without checking anything."}]
    first = app_ai.review_local(str(good_repo))["data"]["ai"]["drawbacks"][0]
    assert first["check"] == "real" and "returns data" in first["check_why"]
    # what the checker saw: the real lines around the quote, with line numbers
    sent = [c for c in fake_ai.calls if "double-check" in c["messages"][0]["content"]][-1]["messages"][1]["content"]
    assert "Quoted code was found" in sent and "def items():" in sent
