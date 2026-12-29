"""Get the code of a repo, and only the code.

A repo can be hundreds of MB because of pictures, videos, data, models or a committed node_modules folder. A review
needs none of them, only to know that they are there. So their content is left out and a small stand-in keeps the name.
First choice is git (a clone without the big files), then GitHub's tarball, extracted safely.
"""
from __future__ import annotations

import contextlib
import io
import os
import re
import shutil
import subprocess  # nosec B404 - only runs git with fixed arguments
import tarfile
from pathlib import Path, PurePosixPath

import httpx

from .github import GitHubError
from .scan import CODE_LANGS, LANGS, NOT_READ, SKIP_DIRS

BIG_FILE = 1_000_000  # bytes: a bigger file is data, a model or a build result, not code to read
NO_CODE = re.compile(r"(?i)\.(png|jpe?g|gif|webp|bmp|tiff?|ico|psd|ai|mp4|mov|avi|mkv|webm|mp3|wav|ogg|flac|m4a|pdf|pptx?|docx?|xlsx?|zip|rar|7z|t?gz|bz2|tar|"
                     r"woff2?|ttf|otf|eot|csv|tsv|parquet|feather|npy|npz|pkl|joblib|h5|hdf5|pt|pth|onnx|safetensors|gguf|bin|exe|dll|so|dylib|jar|apk|aab|"
                     r"class|pyc|db|sqlite3?|glb|gltf|fbx|obj|blend|stl)$")


def _junk_dir(rel: str) -> str:
    """'web/node_modules/x/y.js' -> 'web/node_modules'. '' if the file is in no such folder."""
    parts = PurePosixPath(rel).parts[:-1]
    at = next((i for i, part in enumerate(parts) if part in SKIP_DIRS), None)
    return "/".join(parts[:at + 1]) if at is not None else ""


class _StandIns:
    """Remembers what was left out: the name stays, the content does not. One file is enough for a whole junk folder."""

    def __init__(self, dest: Path):
        self.dest = dest.resolve()
        self.junk: set[str] = set()
        self.big = 0

    def leave_out(self, rel: str, size: int) -> bool:
        """True if this file is not needed for a review. Its stand-in is written at once."""
        folder = _junk_dir(rel)
        if folder:
            if folder not in self.junk:
                self.junk.add(folder)
                self._write(rel, 1)
            return True
        if size > BIG_FILE or NO_CODE.search(rel):
            self.big += size > BIG_FILE
            self._write(rel, BIG_FILE + 1 if size > BIG_FILE and self.big <= 20 else 1)  # 20 are enough to say "big files"
            return True
        return False

    def not_read(self, paths: list[str]) -> None:
        """Too much text for one review: keep the names, and write down how many files were not read."""
        for rel in paths:
            self._write(rel, 1)
        if paths:
            (self.dest / NOT_READ).write_text(str(len(paths)), encoding="utf-8")

    def _write(self, rel: str, size: int) -> None:
        target = (self.dest / rel).resolve()
        if not str(target).startswith(str(self.dest) + os.sep):
            return
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "wb") as f:
                f.truncate(size)
        except OSError:  # a name this computer can't write: the review goes on without it
            pass


def within_budget(files: list[tuple[str, int]], max_bytes: int) -> tuple[list[str], list[str]]:
    """(files to read, files that don't fit). Code comes before text, and files near the top before deep ones."""
    def importance(item: tuple[str, int]) -> tuple:
        path = item[0]
        return (LANGS.get(PurePosixPath(path).suffix.lower()) not in CODE_LANGS and path.count("/") > 0, path.count("/"), item[1])

    keep, rest, used = [], [], 0
    for path, size in sorted(files, key=importance):
        fits = used + size <= max_bytes
        used += size if fits else 0
        (keep if fits else rest).append(path)
    return keep, rest


# ------------------------------------------------------------------ git
def _run_git(args: list[str], timeout: int, cwd: Path | None = None, stdin: bytes | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1", "GIT_NO_LAZY_FETCH": "1"}
    cmd = [shutil.which("git") or "git", "-c", "core.symlinks=false", "-c", "core.longpaths=true", "-c", "core.quotepath=off", "-c", "pack.threads=1",
           "-c", "protocol.file.allow=never", *args]
    return subprocess.run(cmd, cwd=cwd, env=env, input=stdin, capture_output=True, timeout=timeout, check=False)  # nosec B603 - fixed args


def _tree(dest: Path, timeout: int) -> list[tuple[str, int]]:
    """(path, size) of every file. Files that git left out because they are big get the size BIG_FILE + 1."""
    known = _run_git(["cat-file", "--batch-all-objects", "--batch-check=%(objectname) %(objectsize)"], timeout, dest)
    size = dict(line.split() for line in known.stdout.decode().splitlines())
    files = []
    for entry in _run_git(["ls-tree", "-r", "-z", "HEAD"], timeout, dest).stdout.decode("utf-8", errors="replace").split("\0"):
        head, _, path = entry.partition("\t")
        kind = head.split()
        if path and kind[1] == "blob" and kind[0] != "120000":  # no links, no submodules
            files.append((path, int(size.get(kind[2], BIG_FILE + 1))))
    return files


def _git_clone(owner: str, name: str, dest: Path, timeout: int, max_bytes: int) -> bool:
    """Clone without the big files, then write only the files a review reads. False = try the tarball."""
    if not shutil.which("git"):
        return False
    try:
        r = _run_git(["clone", "--quiet", "--depth", "1", "--single-branch", "--no-tags", "--no-checkout",
                      f"--filter=blob:limit={BIG_FILE}", f"https://github.com/{owner}/{name}.git", str(dest)], timeout)
        if r.returncode == 0:
            stand_ins = _StandIns(dest)
            files = [(path, size) for path, size in _tree(dest, timeout) if not stand_ins.leave_out(path, size)]
            wanted, rest = within_budget(files, max_bytes)
            stand_ins.not_read(rest)
            if not wanted:
                return True
            specs = "\0".join(f":(literal){path}" for path in wanted).encode("utf-8", errors="replace")
            r = _run_git(["checkout", "--quiet", "HEAD", "--pathspec-from-file=-", "--pathspec-file-nul"], timeout, dest, specs)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        shutil.rmtree(dest, ignore_errors=True)
        return False
    if r.returncode != 0:
        shutil.rmtree(dest, ignore_errors=True)
        err = r.stderr.decode(errors="ignore").lower()
        if "not found" in err or "could not read username" in err:
            raise GitHubError(f"Repo {owner}/{name} not found. Check the spelling, and that it is public.")
        return False
    return True


# ------------------------------------------------------------------ tarball
def safe_extract(data: bytes, dest: Path, max_bytes: int) -> None:
    """Extract a GitHub tarball: skip links and device files, refuse paths outside dest, leave out what is not code."""
    dest = dest.resolve()
    stand_ins, members = _StandIns(dest), {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for m in tar:
            parts = Path(m.name).parts[1:]  # drop GitHub's "owner-repo-sha/" folder
            if not parts or not m.isfile():
                continue
            rel = Path(*parts)
            target = (dest / rel).resolve()
            if not str(target).startswith(str(dest) + os.sep):
                continue  # path traversal attempt
            if stand_ins.leave_out(rel.as_posix(), m.size):
                continue
            members[rel.as_posix()] = m
        keep, rest = within_budget([(rel, m.size) for rel, m in members.items()], max_bytes)
        for rel in sorted(keep, key=lambda r: members[r].offset):  # in the order of the archive, so it is read only once
            src = tar.extractfile(members[rel])
            if src:
                with contextlib.suppress(OSError):  # a file name that Windows does not allow: go on without it
                    (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                    (dest / rel).write_bytes(src.read())
        stand_ins.not_read(rest)


def download(owner: str, name: str, dest: Path, token: str = "", max_mb: int = 60, timeout: int = 240) -> Path:
    """The code of a repo's newest version in dest (git first, then the tarball)."""
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not _git_clone(owner, name, dest, timeout, max_mb * 1_000_000):
        url = f"https://codeload.github.com/{owner}/{name}/tar.gz/HEAD"
        headers = {"User-Agent": "RepoRound", **({"Authorization": f"Bearer {token}"} if token else {})}
        try:
            r = httpx.get(url, headers=headers, timeout=timeout, follow_redirects=True)
        except httpx.HTTPError as e:
            raise GitHubError(f"Could not download {owner}/{name}: {e}") from e
        if r.status_code == 404:
            raise GitHubError(f"Repo {owner}/{name} not found. Check the spelling, and that it is public.")
        if r.status_code >= 400:
            raise GitHubError(f"Could not download {owner}/{name} (GitHub said {r.status_code}).")
        dest.mkdir(parents=True, exist_ok=True)
        safe_extract(r.content, dest, max_mb * 1_000_000)
    _remove_git(dest / ".git")
    return dest


def _remove_git(folder: Path) -> None:
    """Windows can't delete git's read only files, so make them writable first."""
    for f in folder.rglob("*"):
        if f.is_file():
            f.chmod(0o600)
    shutil.rmtree(folder, ignore_errors=True)
