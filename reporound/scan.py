"""Walk a downloaded repo: which files, languages, tests, configs and key files it has."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", "dist", "build", ".next", ".nuxt",
             "vendor", ".mypy_cache", ".pytest_cache", ".ruff_cache", "coverage", ".idea", ".vscode", "target",
             ".gradle", "bin", "obj", ".dart_tool", ".expo", "site-packages", ".tox", "out"}
LANGS = {".py": "Python", ".ipynb": "Jupyter", ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript",
         ".cjs": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript", ".java": "Java", ".kt": "Kotlin",
         ".c": "C", ".h": "C", ".cpp": "C++", ".cc": "C++", ".hpp": "C++", ".cs": "C#", ".go": "Go", ".rs": "Rust",
         ".rb": "Ruby", ".php": "PHP", ".swift": "Swift", ".dart": "Dart", ".html": "HTML", ".css": "CSS",
         ".scss": "CSS", ".sql": "SQL", ".sh": "Shell", ".ps1": "PowerShell", ".vue": "Vue", ".svelte": "Svelte",
         ".r": "R", ".scala": "Scala", ".lua": "Lua"}
CODE_LANGS = set(LANGS.values()) - {"HTML", "CSS"}
TEST_PAT = re.compile(r"(^|/)(tests?|__tests__|spec)(/|$)|(^|/)test_[^/]+\.py$|_test\.(py|go)$|\.(test|spec)\.[jt]sx?$|Test\.java$")
MAX_TEXT = 400_000  # bytes read per file


@dataclass
class FileInfo:
    path: str  # relative, with forward slashes
    lang: str
    lines: int
    size: int
    is_test: bool


@dataclass
class RepoScan:
    root: Path
    files: list[FileInfo] = field(default_factory=list)
    all_paths: list[str] = field(default_factory=list)  # every file, including non-code (for hygiene checks)
    big_files: list[tuple[str, int]] = field(default_factory=list)
    skipped_dirs: list[str] = field(default_factory=list)  # committed node_modules, venv...

    def text(self, rel: str) -> str:
        p = self.root / rel
        try:
            return p.read_bytes()[:MAX_TEXT].decode("utf-8", errors="ignore")
        except OSError:
            return ""

    def find(self, *patterns: str) -> list[str]:
        """Paths matching any regex (case-insensitive) against the relative path."""
        rx = [re.compile(p, re.I) for p in patterns]
        return [p for p in self.all_paths if any(r.search(p) for r in rx)]

    @property
    def code_files(self) -> list[FileInfo]:
        return [f for f in self.files if f.lang in CODE_LANGS]

    @property
    def source_files(self) -> list[FileInfo]:
        return [f for f in self.code_files if not f.is_test]

    @property
    def test_files(self) -> list[FileInfo]:
        return [f for f in self.code_files if f.is_test]

    def languages(self) -> dict[str, int]:
        """Lines of code per language, biggest first."""
        out: dict[str, int] = {}
        for f in self.files:
            out[f.lang] = out.get(f.lang, 0) + f.lines
        return dict(sorted(out.items(), key=lambda kv: -kv[1]))

    @property
    def total_lines(self) -> int:
        return sum(f.lines for f in self.code_files)

    def tree(self, max_entries: int = 120) -> str:
        """A compact folder tree for the AI (folders first, then files)."""
        lines: list[str] = []
        seen: set[str] = set()
        for p in sorted(self.all_paths, key=lambda s: (s.count("/"), s))[:max_entries * 3]:
            parts = p.split("/")
            for i in range(1, len(parts)):
                d = "/".join(parts[:i])
                if d not in seen:
                    seen.add(d)
                    lines.append("  " * (i - 1) + parts[i - 1] + "/")
            lines.append("  " * (len(parts) - 1) + parts[-1])
            if len(lines) >= max_entries:
                lines.append("…")
                break
        return "\n".join(lines)


def _is_binary(chunk: bytes) -> bool:
    return b"\0" in chunk[:4096]


def git_files(root: Path) -> set[str] | None:
    """For a local folder that is a git repo: only files git tracks or would track (respects .gitignore)."""
    import shutil
    import subprocess  # nosec B404 - fixed git command

    git = shutil.which("git")
    if not git or not (root / ".git").exists():
        return None
    try:
        r = subprocess.run([git, "ls-files", "-co", "--exclude-standard", "-z"], cwd=root, capture_output=True,
                           timeout=30, check=True)  # nosec B603 - fixed args
    except (subprocess.SubprocessError, OSError):
        return None
    return {p for p in r.stdout.decode("utf-8", errors="ignore").split("\0") if p}


JUNK_DIRS = {"node_modules", "venv", ".venv", "env", "__pycache__", "site-packages"}


def _add_file(s: RepoScan, e: Path, rel: str) -> None:
    s.all_paths.append(rel)
    size = e.stat().st_size
    if size > 1_000_000:
        s.big_files.append((rel, size))
    lang = LANGS.get(e.suffix.lower())
    if not lang or size > 2_000_000:
        return
    raw = e.read_bytes()[:MAX_TEXT]
    if not _is_binary(raw):
        s.files.append(FileInfo(rel, lang, raw.count(b"\n") + 1, size, bool(TEST_PAT.search(rel))))


def _enter_dir(s: RepoScan, e: Path, rel: str, tracked: set[str] | None) -> bool:
    """Walk into this folder? Skipped folders that are committed (node_modules, venv) are remembered."""
    if e.name not in SKIP_DIRS and not e.name.endswith(".egg-info"):
        return True
    committed = tracked is None or any(t.startswith(rel + "/") for t in tracked)
    if committed and e.name in JUNK_DIRS:
        s.skipped_dirs.append(rel)
    return False


def scan(root: Path, max_files: int = 4000) -> RepoScan:
    """Every file (respecting .gitignore for local git folders), with language, size and test flags."""
    root = Path(root)
    s = RepoScan(root=root)
    tracked = git_files(root)
    stack = [root]
    while stack and len(s.all_paths) < max_files:
        d = stack.pop()
        try:
            entries = sorted(d.iterdir())
        except OSError:
            continue
        for e in entries:
            rel = e.relative_to(root).as_posix()
            if e.is_symlink():
                continue
            if e.is_dir():
                if _enter_dir(s, e, rel, tracked):
                    stack.append(e)
            elif tracked is None or rel in tracked:
                _add_file(s, e, rel)
    s.all_paths.sort()
    return s
