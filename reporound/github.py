"""Get repos from GitHub: list a user's public repos, read repo details, download the code.

The code is only downloaded and read, never run. Downloads use `git clone --depth 1`
(no API rate limit) and fall back to the tarball, extracted safely (no paths outside the folder,
no links, size limits).
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess  # nosec B404 - only runs git with fixed arguments
import tarfile
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from .public import is_public

API = "https://api.github.com"
_REF = re.compile(r"^(?:https?://|git@)?(?:www\.)?(?:github\.com[/:])?([A-Za-z0-9-]{1,39})/([A-Za-z0-9._-]{1,100}?)(?:\.git)?(?:/.*)?$")
_USER = re.compile(r"^(?:https?://)?(?:www\.)?(?:github\.com/)?@?([A-Za-z0-9-]{1,39})/?$")


class GitHubError(Exception):
    """A readable problem: repo not found, private, rate limit, too big."""


@dataclass
class RepoInfo:
    owner: str
    name: str
    description: str = ""
    homepage: str = ""
    topics: list[str] = field(default_factory=list)
    stars: int = 0
    forks: int = 0
    language: str = ""
    pushed_at: str = ""
    fork: bool = False
    archived: bool = False
    size_kb: int = 0
    default_branch: str = ""
    license: str = ""
    private: bool = False

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"

    @property
    def url(self) -> str:
        return "" if self.owner in ("local", "sample") else f"https://github.com/{self.full_name}"


def parse_repo(text: str) -> tuple[str, str]:
    """'owner/repo', 'github.com/owner/repo', full URLs and .git URLs → (owner, repo)."""
    text = (text or "").strip()
    m = _REF.match(text) if not re.search(r"\s", text) else None
    if not m or m.group(2) in (".", ".."):
        raise GitHubError(f"Not a GitHub repo: {text!r}. Use owner/repo or a github.com link.")
    return m.group(1), m.group(2)


def parse_user(text: str) -> str:
    m = _USER.match((text or "").strip())
    if not m:
        raise GitHubError(f"Not a GitHub username: {text!r}.")
    return m.group(1)


def _client(token: str = "") -> httpx.Client:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "RepoRound"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return httpx.Client(base_url=API, headers=headers, timeout=20, follow_redirects=True)


def _check(r: httpx.Response, what: str) -> None:
    if r.status_code == 404:
        raise GitHubError(f"{what} not found. Check the spelling, and that it is public.")
    if r.status_code in (403, 429) and r.headers.get("x-ratelimit-remaining") == "0":
        if is_public():
            raise GitHubError("RepoRound asked GitHub too many questions this hour, together with other visitors. "
                              "You did nothing wrong. Please try again in an hour. (For the owner: set GITHUB_TOKEN on the server.)")
        raise GitHubError("GitHub's free limit (60 requests an hour) is used up. Wait an hour, "
                          "or add a GITHUB_TOKEN to .env (see START-HERE.md).")
    if r.status_code >= 400:
        raise GitHubError(f"GitHub said {r.status_code} for {what}.")


def _info(d: dict) -> RepoInfo:
    return RepoInfo(owner=d["owner"]["login"], name=d["name"], description=d.get("description") or "",
                    homepage=d.get("homepage") or "", topics=d.get("topics") or [], stars=d.get("stargazers_count", 0),
                    forks=d.get("forks_count", 0), language=d.get("language") or "", pushed_at=d.get("pushed_at") or "",
                    fork=bool(d.get("fork")), archived=bool(d.get("archived")), size_kb=d.get("size", 0),
                    default_branch=d.get("default_branch") or "", license=((d.get("license") or {}).get("spdx_id") or ""), private=bool(d.get("private")))


def list_repos(user: str, token: str = "", include_forks: bool = False, client: httpx.Client | None = None) -> list[RepoInfo]:
    """A user's public repos, most recently pushed first."""
    user = parse_user(user)
    c = client or _client(token)
    repos: list[RepoInfo] = []
    for page in range(1, 6):  # up to 500 repos
        r = c.get(f"/users/{user}/repos", params={"per_page": 100, "page": page, "sort": "pushed"})
        _check(r, f"GitHub user {user!r}")
        batch = r.json()
        repos += [_info(d) for d in batch]
        if len(batch) < 100:
            break
    return [x for x in repos if include_forks or not x.fork]


def repo_info(owner: str, name: str, token: str = "", client: httpx.Client | None = None) -> RepoInfo:
    """Description, homepage, topics and stars. If the API is unavailable, returns just the name."""
    try:
        c = client or _client(token)
        r = c.get(f"/repos/{owner}/{name}")
        _check(r, f"Repo {owner}/{name}")
        return _info(r.json())
    except GitHubError as e:
        if "not found" in str(e):
            raise
        return RepoInfo(owner=owner, name=name)
    except httpx.HTTPError:
        return RepoInfo(owner=owner, name=name)


def _dir_mb(path: Path) -> float:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file() and not f.is_symlink()) / 1e6


def _git_clone(owner: str, name: str, dest: Path, timeout: int) -> bool:
    git = shutil.which("git")
    if not git:
        return False
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"}
    cmd = [git, "-c", "core.symlinks=false", "-c", "protocol.file.allow=never", "clone", "--quiet", "--depth", "1",
           "--single-branch", "--no-tags", f"https://github.com/{owner}/{name}.git", str(dest)]
    try:
        r = subprocess.run(cmd, env=env, capture_output=True, timeout=timeout, check=False)  # nosec B603 - fixed args
    except (subprocess.TimeoutExpired, OSError):
        shutil.rmtree(dest, ignore_errors=True)
        return False
    if r.returncode != 0:
        shutil.rmtree(dest, ignore_errors=True)
        err = r.stderr.decode(errors="ignore").lower()
        if "not found" in err or "could not read username" in err:
            raise GitHubError(f"Repo {owner}/{name} not found. Check the spelling, and that it is public.")
        return False
    return True


def safe_extract(data: bytes, dest: Path, max_bytes: int) -> None:
    """Extract a GitHub tarball: skip links and device files, refuse paths outside dest, stop past max_bytes."""
    dest = dest.resolve()
    total = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for m in tar.getmembers():
            parts = Path(m.name).parts[1:]  # drop GitHub's "owner-repo-sha/" folder
            if not parts or not (m.isfile() or m.isdir()):
                continue
            target = (dest / Path(*parts)).resolve()
            if not str(target).startswith(str(dest) + os.sep):
                continue  # path traversal attempt
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            total += m.size
            if total > max_bytes:
                raise GitHubError(f"Repo is bigger than {max_bytes // 1_000_000} MB, which is too big to review.")
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tar.extractfile(m)
            if src:
                target.write_bytes(src.read())


def download(owner: str, name: str, dest: Path, token: str = "", max_mb: int = 60, timeout: int = 120) -> Path:
    """Download a repo's latest code into dest (git clone first, then the tarball)."""
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not _git_clone(owner, name, dest, timeout):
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
        dest.mkdir(parents=True)
        safe_extract(r.content, dest, max_mb * 1_000_000)
    shutil.rmtree(dest / ".git", ignore_errors=True)
    if _dir_mb(dest) > max_mb:
        shutil.rmtree(dest, ignore_errors=True)
        raise GitHubError(f"Repo is bigger than {max_mb} MB, which is too big to review.")
    return dest
