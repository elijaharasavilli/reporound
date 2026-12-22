"""Repo Review: checks a repo the way a recruiter, a senior engineer and a security reviewer would.

Everything here is static: files are read, never run. Python is checked with ruff (pyflakes,
bugbear, bandit security rules, complexity); other languages with careful pattern checks.
The result is a score out of 100 in 6 categories, the strengths, and a fix list sorted by impact.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess  # nosec B404 - only runs ruff with fixed arguments
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from .github import RepoInfo
from .rules import JS_FIX, JS_RULES, README_SECTIONS, RUFF_FIX, RUFF_SEVERITY, SECRET_RULES
from .scan import RepoScan

CATEGORIES = {  # name: (weight, what it means)
    "Security": (25, "No leaked keys, no dangerous code patterns"),
    "Testing & CI": (20, "Automated tests that run on every push"),
    "Code quality": (20, "Readable, small, bug-free code"),
    "Documentation": (15, "A README that explains, shows and lets anyone run it"),
    "Project hygiene": (10, "The files every serious repo has"),
    "Recruiter appeal": (10, "What a recruiter sees in the first 30 seconds"),
}
SEV_ORDER = {"high": 0, "medium": 1, "low": 2}
SHOWCASE_CAP = 69  # a repo with no source code can't score like a strong code repo


@dataclass
class Finding:
    id: str
    category: str
    severity: str  # high | medium | low
    title: str
    detail: str
    fix: str
    cost: float  # points lost in its category
    where: list[str] = field(default_factory=list)  # "path:line" examples


@dataclass
class Review:
    repo: str
    url: str
    score: int
    grade: str
    categories: dict[str, dict]
    findings: list[Finding]
    strengths: list[str]
    stats: dict
    ai_summary: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["findings"] = [asdict(f) for f in self.findings]
        return d


def grade(score: float) -> str:
    return "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 55 else "D" if score >= 40 else "F"


# ------------------------------------------------------------------ secrets
SECRET_RX = [(n, re.compile(p)) for n, p in SECRET_RULES]
PLACEHOLDER = re.compile(r"(?i)x{6,}|your[_-]|example|dummy|placeholder|<|\.\.\.|changeme|fake|test")
# A Firebase WEB config (apiKey next to an authDomain on firebaseapp.com) is public by design:
# it only names the project, and Firestore rules protect the data. Google says it's safe to commit.
FIREBASE_WEB_KEY = re.compile(r"""apiKey["']?\s*[:=]\s*["']AIza""")


def _is_firebase_web_config(line: str, text: str) -> bool:
    return bool(FIREBASE_WEB_KEY.search(line)) and "firebaseapp.com" in text
TEXT_EXT = re.compile(r"\.(py|js|jsx|ts|tsx|mjs|cjs|json|ya?ml|toml|ini|cfg|env|txt|md|sh|ps1|java|kt|go|rs|rb|php|cs|dart|html|ipynb|properties|xml|gradle)$|(^|/)\.env[^/]*$|(^|/)Dockerfile$", re.I)


def find_secrets(s: RepoScan) -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    for rel in s.all_paths:
        if not TEXT_EXT.search(rel):
            continue
        text = s.text(rel)
        for i, line in enumerate(text.splitlines(), 1):
            if len(line) > 3000:
                continue
            for name, rx in SECRET_RX:
                m = rx.search(line)
                if m and not PLACEHOLDER.search(m.group(0)) and not _is_firebase_web_config(line, text):
                    hits.append((name, f"{rel}:{i}"))
    return hits


# ------------------------------------------------------------------ python (ruff + ast)
RUFF_SELECT = "F,E9,B,S,C901"
# Noisy rules that are rarely real problems in student projects.
RUFF_IGNORE = "S603,S607,S310,S404,S101,B905,B008,S108,S112,S110"
NOT_A_SECRET_NAME = re.compile(r'(?i)(url|uri|endpoint|path|dir|file|type|header|field|prefix|name)"\s*$')
SKIP_IN_TESTS = ("S101", "S105", "S106", "S311", "S108", "B011", "S104", "S608", "S602", "S307")


def _ruff_rule(code: str) -> tuple[str, str, float, str]:
    for k in sorted(RUFF_SEVERITY, key=len, reverse=True):
        if code.startswith(k):
            return RUFF_SEVERITY[k]
    return ("Code quality", "low", 1, "Lint warning")


def run_ruff(s: RepoScan) -> list[dict]:
    if not any(f.lang == "Python" for f in s.files):
        return []
    cmd = [sys.executable, "-m", "ruff", "check", "--isolated", "--no-cache", "--exit-zero", "--output-format", "json",
           "--select", RUFF_SELECT, "--ignore", RUFF_IGNORE, "--target-version", "py310", "."]
    try:
        r = subprocess.run(cmd, cwd=s.root, capture_output=True, timeout=120, check=False)  # nosec B603 - fixed args
        items = json.loads(r.stdout or b"[]")
    except (subprocess.TimeoutExpired, OSError, json.JSONDecodeError):
        return []
    out = []
    for it in items:
        rel = str(it.get("filename", "")).replace("\\", "/")
        root = str(s.root.resolve()).replace("\\", "/")
        rel = rel[len(root) + 1:] if rel.startswith(root) else rel
        code = it.get("code") or "E999"
        is_test = bool(re.search(r"(^|/)tests?/|test_|_test\.py|conftest\.py", rel))
        if is_test and code.startswith(SKIP_IN_TESTS):
            continue
        if code in ("S105", "S106", "S107") and NOT_A_SECRET_NAME.search(it.get("message", "")):
            continue  # TOKEN_URL = "https://..." is a web address, not a password
        out.append({"code": code, "path": rel, "line": (it.get("location") or {}).get("row", 0), "message": it.get("message", "")})
    return out


def python_shapes(s: RepoScan) -> dict:
    """Long functions, functions with many parameters, bare excepts (from the syntax tree)."""
    long_funcs, many_args, bare = [], [], []
    for f in s.source_files:
        if f.lang != "Python":
            continue
        try:
            tree = ast.parse(s.text(f.path))
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                n = (node.end_lineno or node.lineno) - node.lineno + 1
                # Don't count functions defined inside (route handlers in an app factory are judged on their own).
                n -= sum((d.end_lineno or d.lineno) - d.lineno + 1 for d in node.body
                         if isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)))
                if n > 60:
                    long_funcs.append((f"{f.path}:{node.lineno}", node.name, n))
                nargs = len([a for a in node.args.args + node.args.kwonlyargs if a.arg not in ("self", "cls")])
                if nargs > 8:
                    many_args.append((f"{f.path}:{node.lineno}", node.name, nargs))
            elif isinstance(node, ast.ExceptHandler) and node.type is None:
                bare.append(f"{f.path}:{node.lineno}")
    long_funcs.sort(key=lambda x: -x[2])
    return {"long_funcs": long_funcs, "many_args": many_args, "bare_except": bare}


# ------------------------------------------------------------------ other languages
CORS_ANY = re.compile(r"allow_origins\s*=\s*\[\s*['\"]\*['\"]|Access-Control-Allow-Origin['\"]?\s*[,:]\s*['\"]\*|\bcors\(\s*\)|origin:\s*['\"]\*['\"]")
DEBUG_ON = re.compile(r"\.run\([^)]*debug\s*=\s*True|^\s*DEBUG\s*=\s*True", re.M)
TODO = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b")


def js_checks(s: RepoScan) -> dict[str, list[str]]:
    hits: dict[str, list[str]] = {r[0]: [] for r in JS_RULES}
    for f in s.source_files:
        if f.lang not in ("JavaScript", "TypeScript", "Vue", "Svelte") or re.search(r"\.min\.js$|(^|/)(public|static)/", f.path):
            continue
        for i, line in enumerate(s.text(f.path).splitlines(), 1):
            if line.lstrip().startswith(("//", "*")):
                continue
            for rid, _c, _s, _cost, _t, rx, only_ts in JS_RULES:
                if only_ts and f.lang != "TypeScript":
                    continue
                if re.search(rx, line):
                    hits[rid].append(f"{f.path}:{i}")
    return hits


def _comparable_lines(text: str) -> list[tuple[int, str]]:
    """(line number, line) for the lines worth comparing: no comments, braces or imports.

    A long import list written one name per line ("from .x import (" ... ")", or "import {" ... "} from") is
    skipped too: two files that import the same names are not copy-paste code."""
    out: list[tuple[int, str]] = []
    closing = ""
    for i, raw in enumerate(text.splitlines(), 1):
        ln = raw.strip()
        if closing:
            if closing in ln:
                closing = ""
            continue
        if ln.startswith(("import ", "from ")) and ln.endswith(("(", "{")):
            closing = ")" if ln.endswith("(") else "}"
            continue
        if len(ln) > 3 and not ln.startswith(("#", "//", "import ", "from ", "*", "}", ")")):
            out.append((i, ln))
    return out


def duplicates(s: RepoScan, window: int = 8) -> list[tuple[str, str]]:
    """Blocks of 8+ identical lines appearing in two places (copy-paste code)."""
    seen: dict[str, str] = {}
    dups: list[tuple[str, str]] = []
    reported: set[tuple[str, str]] = set()
    for f in s.source_files:
        lines = _comparable_lines(s.text(f.path))
        for k in range(len(lines) - window + 1):
            chunk = "\n".join(ln for _, ln in lines[k:k + window])
            h = hashlib.sha1(chunk.encode(), usedforsecurity=False).hexdigest()
            here = f"{f.path}:{lines[k][0]}"
            if h in seen:
                pair = (seen[h].split(":")[0], f.path)
                if pair not in reported:
                    reported.add(pair)
                    dups.append((seen[h], here))
            else:
                seen[h] = here
    return dups


def count_tests(s: RepoScan) -> int:
    n = 0
    for f in s.test_files:
        t = s.text(f.path)
        n += len(re.findall(r"^\s*(?:async\s+)?def\s+test_\w*", t, re.M))
        n += len(re.findall(r"\b(?:it|test)\s*\(\s*['\"`]", t))
        n += len(re.findall(r"@Test\b", t))
        n += len(re.findall(r"^func\s+Test\w+\(", t, re.M))
    return n


TEST_CMD = re.compile(r"pytest|unittest|npm (?:run )?test|yarn (?:run )?test|pnpm (?:run )?test|bun (?:run )?test|deno test|vitest|jest|go test|mvn |gradle|flutter test|cargo test|tox|nox|node --test|npm run check")


# ------------------------------------------------------------------ README


def readme_facts(s: RepoScan, info: RepoInfo) -> dict:
    paths = [p for p in s.all_paths if re.fullmatch(r"(?i)readme(\.md|\.rst|\.txt)?", p)]
    if not paths:
        return {"exists": False}
    text = s.text(paths[0])
    words = len(re.findall(r"\w+", re.sub(r"```.*?```", " ", text, flags=re.S)))
    imgs = re.findall(r"!\[[^\]]*\]\(([^)]+)\)|<img[^>]+src=['\"]([^'\"]+)", text)
    img_urls = [a or b for a, b in imgs]
    screenshots = [u for u in img_urls if not re.search(r"shields\.io|badge|/actions/workflows/|codecov|pepy", u, re.I)]
    video = bool(re.search(r"user-attachments/assets|\.mp4|\.gif|youtu\.?be|loom\.com", text, re.I))
    live = info.homepage or next(iter(re.findall(r"https?://[^\s)\]]+\.(?:vercel\.app|netlify\.app|github\.io|onrender\.com|"
                                                 r"streamlit\.app|pages\.dev|web\.app|firebaseapp\.com|fly\.dev|railway\.app|"
                                                 r"herokuapp\.com|hf\.space)[^\s)\]]*|https?://(?:pypi\.org/project|www\.npmjs\.com/package|marketplace\.visualstudio\.com|chromewebstore\.google\.com|play\.google\.com|t\.me)/[^\s)\]]+", text)), "")
    return {"exists": True, "path": paths[0], "words": words,
            "sections": {k: bool(re.search(v, text)) for k, v in README_SECTIONS.items()},
            "code_blocks": text.count("```") // 2, "badges": len(img_urls) - len(screenshots),
            "screenshots": len(screenshots), "video": video, "live_demo": live,
            "windows_paths": bool(re.search(r"\b[D-Z]:\\\\?[A-Za-z]|[A-Z]:\\\\?Users\\\\?[A-Za-z]|/(home|Users)/[a-z][\w.-]+/(Desktop|Downloads|Documents|Projects)", text)), "text": text}


# ------------------------------------------------------------------ detection helpers
def deps_text(s: RepoScan) -> str:
    files = s.find(r"(^|/)(requirements[^/]*\.txt|pyproject\.toml|package\.json|setup\.py|Pipfile|pom\.xml|build\.gradle(\.kts)?|go\.mod|Cargo\.toml|pubspec\.yaml)$")
    return "\n".join(s.text(f) for f in files[:8])


def env_vars_used(s: RepoScan) -> list[str]:
    names: set[str] = set()
    for f in s.source_files:
        t = s.text(f.path)
        names.update(re.findall(r"os\.(?:environ(?:\.get)?\s*[\[(]\s*|getenv\s*\(\s*)['\"]([A-Z][A-Z0-9_]{2,})['\"]", t))
        names.update(re.findall(r"process\.env\.([A-Z][A-Z0-9_]{2,})", t))
        names.update(re.findall(r"import\.meta\.env\.([A-Z][A-Z0-9_]{2,})", t))
    return sorted(names)


# ------------------------------------------------------------------ the review
class _Ctx:
    """Shared state while one repo is reviewed: the scan, the findings so far, and facts the sections share."""

    def __init__(self, s: RepoScan, info: RepoInfo, now: datetime):
        self.s, self.info, self.now = s, info, now
        self.F: list[Finding] = []
        self.good: list[str] = []
        self.code = s.source_files
        self.loc = sum(f.lines for f in self.code)
        self.langs = s.languages()
        self.main_lang = next((lang for lang in self.langs if lang in {f.lang for f in self.code}), info.language or "")
        self.is_python = any(f.lang == "Python" for f in self.code)
        self.is_js = any(f.lang in ("JavaScript", "TypeScript") for f in self.code)
        self.ruff: list[dict] = []
        self.tests = 0
        self.workflows: list[str] = []
        self.rd: dict = {}
        self.envs: list[str] = []

    def add(self, id_: str, cat: str, sev: str, title: str, detail: str, fix: str, cost: float, where=None) -> None:
        self.F.append(Finding(id_, cat, sev, title, detail, fix, float(cost), list(dict.fromkeys(where or []))[:5]))

def _security(c: _Ctx) -> None:
    """Leaked keys, committed .env, ruff security/bug rules, CORS, debug mode, JS pitfalls."""
    s, add, good, F = c.s, c.add, c.good, c.F
    secrets = find_secrets(s)
    if secrets:
        kinds = sorted({k for k, _ in secrets})
        add("secrets", "Security", "high", f"Possible leaked secrets: {', '.join(kinds)}",
            f"{len(secrets)} place(s) look like real keys. Anyone can copy keys from a public repo, and bots scan GitHub for them within minutes.",
            "Revoke these keys now and make new ones. Then move keys to .env (in .gitignore), and remove them from git history "
            "(git filter-repo or BFG). Deleting the line in a new commit is NOT enough.", 15, [w for _, w in secrets])
    env_files = [p for p in s.all_paths if re.search(r"(^|/)\.env(\.(local|prod|production|dev|development))?$", p)]
    if env_files:
        add("env-committed", "Security", "high", ".env file committed to the repo",
            "The .env file usually holds real passwords and API keys.", "Delete it from the repo, add `.env` to .gitignore, "
            "rotate any key that was in it, and commit a .env.example with empty values instead.", 10, env_files)
    c.ruff = run_ruff(s)
    _lint_findings(c)
    _pattern_findings(c)
    if not any(f.category == "Security" for f in F):
        good.append("No leaked keys or dangerous code patterns found")


def _lint_findings(c: _Ctx) -> None:
    """Group ruff's results by rule: one finding per rule, with up to 5 places."""
    by_code: dict[str, list[dict]] = {}
    ruff, add = c.ruff, c.add
    for it in ruff:
        by_code.setdefault(it["code"], []).append(it)
    for rule, items in sorted(by_code.items()):
        cat, sev, cost, title = _ruff_rule(rule)
        if all("seems safe" in i["message"] for i in items):
            sev, cost, title = "low", 1, "Shell command with a fixed string (safe today, risky if changed)"
        if title == "Security warning":
            title = f"Security warning: {items[0]['message'][:70]}"
        n = len(items)
        scale = 1 if n == 1 else 1.5 if n < 5 else 2
        add(f"ruff-{rule}", cat, sev, f"{title} ({n}×)" if n > 1 else title, f"Rule {rule}: {items[0]['message']}",
            RUFF_FIX.get(rule[:4], RUFF_FIX.get(rule[:1], "See https://docs.astral.sh/ruff/rules/ for this rule and fix each place.")),
            cost * scale, [f"{i['path']}:{i['line']}" for i in items])


def _pattern_findings(c: _Ctx) -> None:
    """CORS, debug mode and the JavaScript checks (patterns ruff doesn't cover)."""
    s, code, is_js, add = c.s, c.code, c.is_js, c.add
    cors = [f"{f.path}" for f in code if CORS_ANY.search(s.text(f.path))]
    if cors:
        add("cors-any", "Security", "medium", "CORS allows every website", "Any website can call your API from a visitor's browser.",
            "Allow only your own frontend's URL (read it from an env variable).", 3, cors)
    debug = [f.path for f in code if DEBUG_ON.search(s.text(f.path))]
    if debug:
        add("debug-on", "Security", "medium", "Debug mode switched on in code", "Debug pages can show code and allow running commands.",
            "Read debug from an env variable that is off by default.", 3, debug)
    js = js_checks(s) if is_js else {}
    for rid, cat, sev, cost, title, _rx, _ts in JS_RULES:
        where = js.get(rid) or []
        if not where:
            continue
        n = len(where)
        if rid in ("js-console", "ts-any", "js-var") and n < 3:
            continue
        add(rid, cat, sev, f"{title} ({n}×)", f"Found in {len({w.split(':')[0] for w in where})} file(s).", JS_FIX[rid],
            cost * (1 if n < 5 else 1.5 if n < 20 else 2), where)


def _testing(c: _Ctx) -> None:
    """Tests exist, enough of them, and CI runs them."""
    s, loc, is_python, add, good = c.s, c.loc, c.is_python, c.add, c.good
    tests = count_tests(s)
    workflows = s.find(r"^\.github/workflows/.+\.ya?ml$")
    other_ci = s.find(r"^(\.gitlab-ci\.yml|\.circleci/|azure-pipelines\.yml|\.travis\.yml)")
    ci_runs_tests = any(TEST_CMD.search(s.text(w)) for w in workflows + other_ci)
    if not s.test_files:
        add("no-tests", "Testing & CI", "high", "No automated tests",
            "Without tests nobody (including you) can change the code safely, and interviewers always ask how you tested it.",
            ("Add pytest and write tests for your core logic first (the functions that compute or decide things)."
             if is_python else "Add a test runner (Vitest or Jest) and test your core logic first."), 12)
    else:
        ratio = sum(f.lines for f in s.test_files) / max(loc, 1)
        good.append(f"{tests} automated tests in {len(s.test_files)} test file(s)")
        if tests < 5 or ratio < 0.08:
            add("few-tests", "Testing & CI", "medium", f"Only {tests} tests for {loc:,} lines of code",
                f"Test code is {ratio:.0%} of the source size. Important paths are probably untested.",
                "Add tests for error cases and edge cases (empty input, API down, bad data), not only the happy path.", 5)
    if not workflows and not other_ci:
        add("no-ci", "Testing & CI", "high" if s.test_files else "medium", "No CI (tests don't run automatically on GitHub)",
            "A green CI badge tells a recruiter your code works, without them running anything.",
            "Add .github/workflows/ci.yml that installs dependencies and runs the tests on every push, then add the badge to the README.", 8)
    elif not ci_runs_tests:
        add("ci-no-tests", "Testing & CI", "medium", "CI exists but doesn't run tests", "The workflow builds or deploys but never tests.",
            "Add a test step (pytest, npm test...) before any deploy step.", 4, workflows)
    else:
        good.append("CI runs the tests on every push")
    c.tests, c.workflows = tests, workflows


def _quality(c: _Ctx) -> None:
    """Long or complex functions, bare excepts, huge files, copy-paste, TODOs."""
    s, code, is_python, add, good, F = c.s, c.code, c.is_python, c.add, c.good, c.F
    shapes = python_shapes(s) if is_python else {"long_funcs": [], "many_args": [], "bare_except": []}
    if shapes["long_funcs"]:
        lf = shapes["long_funcs"]
        add("long-funcs", "Code quality", "medium" if lf[0][2] > 120 else "low",
            f"{len(lf)} very long function(s), the longest is {lf[0][1]}() at {lf[0][2]} lines",
            "Long functions are hard to read, test and change.", "Split each into smaller functions with clear names, one job each.",
            min(2 + len(lf) * 0.5, 5), [w for w, _, _ in lf])
    if shapes["many_args"]:
        add("many-args", "Code quality", "low", f"{len(shapes['many_args'])} function(s) take 9+ parameters",
            "Too many parameters usually means the function does too much.", "Group related values into a dataclass or dict.", 1,
            [w for w, _, _ in shapes["many_args"]])
    if shapes["bare_except"]:
        add("bare-except", "Code quality", "medium", f"`except:` with no exception type ({len(shapes['bare_except'])}×)",
            "It hides every error, even typos and Ctrl+C, so bugs fail silently.",
            "Catch the specific exception (e.g. `except httpx.HTTPError as e:`) and log it.", 3, shapes["bare_except"])
    big = sorted([f for f in code if f.lines > 600], key=lambda f: -f.lines)
    if big:
        add("big-files", "Code quality", "low", f"{len(big)} file(s) over 600 lines ({big[0].path}: {big[0].lines})",
            "Huge files usually mix several responsibilities.", "Split by responsibility (e.g. routes, services, database).",
            min(1 + len(big) * 0.5, 3), [f.path for f in big])
    dups = duplicates(s)
    if dups:
        add("duplicates", "Code quality", "low" if len(dups) < 4 else "medium", f"Copy-pasted code in {len(dups)} place(s)",
            "The same 8+ lines appear in two places, so a bug fix in one copy misses the other.",
            "Move the shared code into one function and call it from both places.", min(1 + len(dups) * 0.5, 4),
            [f"{a} = {b}" for a, b in dups])
    todos = [f"{f.path}" for f in code if TODO.search(s.text(f.path))]
    if len(todos) >= 3:
        add("todos", "Code quality", "low", f"TODO/FIXME notes in {len(todos)} files", "Unfinished work visible to reviewers.",
            "Finish them, or move them to GitHub Issues.", 1, todos)
    if code and not [f for f in F if f.category == "Code quality" and f.severity != "low"]:
        good.append("Code is clean: no likely bugs, no huge functions")


def _docs(c: _Ctx) -> None:
    """README: exists, long enough, the key sections, visuals, no local paths."""
    s, info, add, good = c.s, c.info, c.add, c.good
    rd = readme_facts(s, info)
    if not rd["exists"]:
        add("no-readme", "Documentation", "high", "No README", "The README is the first (and often only) thing a recruiter reads.",
            "Add README.md: one-line pitch, screenshot or demo GIF, features, tech stack, how to run it, how to test it.", 15)
    else:
        if rd["words"] < 150:
            add("short-readme", "Documentation", "high", f"README is very short ({rd['words']} words)",
                "It doesn't explain what the project does or why it matters.",
                "Write: what problem it solves, who it's for, features, how it works, how to run it.", 6)
        names = {"install": "how to install and run it", "usage": "how to use it, with an example",
                 "features": "what it does (features)", "tech": "tech stack / how it works"}
        missing = [names[k] for k, ok in rd["sections"].items() if not ok]
        if missing:
            add("readme-sections", "Documentation", "medium" if len(missing) > 1 else "low",
                f"README is missing: {', '.join(missing)}", "Readers can't find the basics quickly.",
                "Add a short section with a heading for each one.", 1.5 * len(missing))
        if not rd["screenshots"] and not rd["video"]:
            add("no-visuals", "Documentation", "medium", "No screenshot, GIF or demo video in the README",
                "People decide in seconds; a picture shows the project working.", "Add 1-2 screenshots or a short GIF at the top.", 4)
        if rd["windows_paths"]:
            add("local-paths", "Documentation", "low", "README contains paths from your own computer (like C:\\ or E:\\)",
                "Other people don't have your folders, so the steps won't work for them.", "Use relative paths and generic commands.", 1)
        if rd["words"] >= 150 and not missing:
            good.append("README covers setup, usage, features and tech")
        if rd["screenshots"] or rd["video"]:
            good.append("README shows the project with images or video")
    c.rd = rd


def _hygiene(c: _Ctx) -> None:
    """.gitignore, LICENSE, dependency files, .env.example, committed junk."""
    s, info, code, add = c.s, c.info, c.code, c.add
    has = lambda rx: bool(s.find(rx))  # noqa: E731
    if not has(r"^\.gitignore$"):
        add("no-gitignore", "Project hygiene", "medium", "No .gitignore", "Secrets, caches and build files end up in the repo.",
            "Add a .gitignore for your language (github.com/github/gitignore) and include .env.", 3)
    if not has(r"^(LICEN[CS]E|COPYING)(\.\w+)?$") and not info.license:
        add("no-license", "Project hygiene", "low", "No LICENSE", "Without a licence, nobody may legally reuse your code.",
            "Add an MIT licence: GitHub → Add file → Create new file → name it LICENSE → Choose a license template.", 2)
    deps = s.find(r"(^|/)(requirements[^/]*\.txt|pyproject\.toml|setup\.py|Pipfile|package\.json|pom\.xml|build\.gradle(\.kts)?|go\.mod|Cargo\.toml|pubspec\.yaml)$")
    if code and not deps:
        add("no-deps", "Project hygiene", "medium", "No dependency file (requirements.txt / package.json)",
            "Nobody can install the libraries your code needs.", "pip freeze > requirements.txt (or keep package.json in the repo).", 3)
    reqs = [p for p in deps if p.endswith(".txt")]
    unpinned = [ln.strip() for p in reqs for ln in s.text(p).splitlines()
                if ln.strip() and not ln.startswith(("#", "-")) and not re.search(r"[=<>~]", ln)]
    if len(unpinned) >= 3:
        add("unpinned", "Project hygiene", "low", f"{len(unpinned)} dependencies have no version",
            "A new release of a library can break your project overnight.", "Pin versions, e.g. fastapi>=0.110,<1.", 1, unpinned)
    envs = env_vars_used(s)
    secret_like = [e for e in envs if re.search(r"KEY|TOKEN|SECRET|PASSWORD|DATABASE|_URL|DSN|CLIENT_ID", e)]
    if secret_like and not has(r"(^|/)\.env\.(example|sample|template)$|(^|/)example\.env$"):
        add("no-env-example", "Project hygiene", "low", "Code reads env variables but there's no .env.example",
            f"Others can't guess which settings to set: {', '.join(secret_like[:6])}.",
            "Add .env.example listing every variable with an empty value and a comment.", 2)
    if s.skipped_dirs:
        add("junk-dirs", "Project hygiene", "medium", f"Generated folders committed: {', '.join(sorted(set(s.skipped_dirs))[:4])}",
            "These are created on install and make the repo huge.", "git rm -r --cached <folder>, then add it to .gitignore.", 3, s.skipped_dirs)
    junk = s.find(r"(^|/)(\.DS_Store|Thumbs\.db|desktop\.ini)$|\.pyc$")
    if junk:
        add("junk-files", "Project hygiene", "low", f"OS/cache junk files committed ({len(junk)})", "Looks careless.",
            "Delete them and add the patterns to .gitignore.", 1, junk)
    bigf = [p for p, size in s.big_files if not re.search(r"\.(png|jpe?g|gif|webp|svg|mp4|webm|ico|pdf|woff2?)$", p, re.I)]
    if bigf:
        add("big-blobs", "Project hygiene", "low", f"{len(bigf)} large file(s) over 1 MB committed", "Large data or model files slow every clone.",
            "Download them in a setup script, or use Git LFS / a release asset.", 1, bigf)
    c.envs = envs


def _recruiter(c: _Ctx) -> None:
    """Description, topics, live demo, recent activity, not a fork."""
    info, rd, add, good, now = c.info, c.rd, c.add, c.good, c.now
    if not info.description and info.pushed_at:
        add("no-description", "Recruiter appeal", "medium", "No repo description on GitHub",
            "The description shows in search results and on your profile.", "Repo page → ⚙ next to About → add one clear sentence.", 3)
    if info.pushed_at and not info.topics:
        add("no-topics", "Recruiter appeal", "low", "No topics on GitHub", "Topics make the repo show up in GitHub search.",
            "Add 5-8 topics in About (e.g. python, fastapi, llm, telegram-bot).", 2)
    if rd.get("live_demo") or info.homepage:
        good.append("Has a live demo link")
    elif rd.get("video"):
        # Bots, laptop tools and CLIs can't run on a website: a demo video is the proof a recruiter can click.
        good.append("Has a demo video in the README")
    elif rd.get("exists"):
        add("no-live-demo", "Recruiter appeal", "medium", "No live demo link or demo video",
            "Recruiters rarely clone a repo; a link they can click or a short video is worth more than any text.",
            "Deploy it free (Vercel, Render, Streamlit Cloud, GitHub Pages) and add the link to About and the README top. "
            "If it can't run on a website (a bot, a laptop tool), put a 1 minute demo video at the top of the README.", 4)
    if info.pushed_at:
        try:
            age = (now - datetime.fromisoformat(info.pushed_at.replace("Z", "+00:00"))).days
        except ValueError:
            age = 0
        if age > 365:
            add("stale", "Recruiter appeal", "low", f"Last updated {age // 30} months ago", "Looks abandoned.",
                "Make a small real improvement, or archive it and pin your newer work instead.", 2)
    if info.fork:
        add("is-fork", "Recruiter appeal", "medium", "This repo is a fork", "Forks don't show your own work unless you changed a lot.",
            "Pin your own repos instead, or explain in the README what you added.", 3)


def _showcase(F: list[Finding], cats: dict[str, dict]) -> None:
    """A showcase repo (README, screenshots, no source) can't be judged on code or tests, so those two
    categories are skipped and the rest is scaled to 100. One finding says why that still costs."""
    F[:] = [f for f in F if f.category not in ("Code quality", "Testing & CI")]
    for name in ("Code quality", "Testing & CI"):
        cats[name].update(score=0, issues=0, skipped=True)
    F.append(Finding("no-code", "Recruiter appeal", "medium", "No source code in this repo",
                     "This looks like a showcase repo. Recruiters can see the README but can't judge your code, "
                     f"so code and test checks were skipped and the score is capped at {SHOWCASE_CAP}.",
                     "If you can, make the code public (or a clean copy of it). Otherwise link a public repo "
                     "with a sample of the code in the README.", 3.0))
    cats["Recruiter appeal"]["score"] = round(max(0.0, cats["Recruiter appeal"]["score"] - 3), 1)
    cats["Recruiter appeal"]["issues"] += 1


def review(s: RepoScan, info: RepoInfo, now: datetime | None = None) -> Review:
    """Run every check, then score each category: it starts full and loses each finding's cost."""
    c = _Ctx(s, info, now or datetime.now(timezone.utc))
    for section in (_security, _testing, _quality, _docs, _hygiene, _recruiter):
        section(c)
    F, good, code, loc, langs, main_lang = c.F, c.good, c.code, c.loc, c.langs, c.main_lang
    tests, workflows, envs, rd, ruff = c.tests, c.workflows, c.envs, c.rd, c.ruff
    cats: dict[str, dict] = {}
    for name, (weight, about) in CATEGORIES.items():
        lost = sum(f.cost for f in F if f.category == name)
        cats[name] = {"score": round(max(0.0, weight - lost), 1), "max": weight, "about": about,
                      "issues": sum(1 for f in F if f.category == name)}
    if not code:
        _showcase(F, cats)
    counted = [c for c in cats.values() if not c.get("skipped")]
    total = round(100 * sum(c["score"] for c in counted) / max(sum(c["max"] for c in counted), 1))
    if not code:
        total = min(total, SHOWCASE_CAP)
    F.sort(key=lambda f: (SEV_ORDER[f.severity], -f.cost))
    stats = {"lines_of_code": loc, "files": len(s.all_paths), "code_files": len(code), "test_files": len(s.test_files),
             "tests": tests, "languages": dict(list(langs.items())[:6]), "main_language": main_lang,
             "ci_workflows": len(workflows), "env_vars": envs[:20], "readme_words": rd.get("words", 0),
             "stars": info.stars, "has_live_demo": bool(rd.get("live_demo") or info.homepage), "ruff_issues": len(ruff)}
    return Review(info.full_name, info.url, total, grade(total), cats, F, good, stats)
