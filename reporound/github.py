"""Ask GitHub: list a user's public repos and read repo details. The code itself comes with download.py."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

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
    def is_profile_page(self) -> bool:
        """The repo named like its owner: GitHub shows its README on top of the profile. It is no project."""
        return bool(self.name) and self.name.lower() == self.owner.lower()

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


TOKEN = {"refused": False}  # GitHub said no to our token: wrong, expired or deleted. The web app tells the owner.


def _get(c: httpx.Client, path: str, params: dict | None = None) -> httpx.Response:
    """One question to GitHub. With a token that GitHub refuses, ask again without it: public repos need none."""
    r = c.get(path, params=params)
    if r.status_code == 401 and c.headers.pop("Authorization", None):
        TOKEN["refused"] = True
        r = c.get(path, params=params)
    return r


def _check(r: httpx.Response, what: str) -> None:
    if r.status_code == 404:
        raise GitHubError(f"{what} not found. Check the spelling, and that it is public.")
    if r.status_code in (403, 429) and r.headers.get("x-ratelimit-remaining") == "0":
        if is_public():
            raise GitHubError("RepoRound asked GitHub too many questions this hour, together with other visitors. "
                              "You did nothing wrong. Please try again in an hour. (For the owner: set GITHUB_TOKEN on the server.)")
        if TOKEN["refused"]:
            raise GitHubError("GitHub refused your GITHUB_TOKEN (wrong, expired or deleted), and the free limit without a token is "
                              "used up. Put a new token in .env and start RepoRound again (see START-HERE.md).")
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
        r = _get(c, f"/users/{user}/repos", params={"per_page": 100, "page": page, "sort": "pushed"})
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
        r = _get(c, f"/repos/{owner}/{name}")
        _check(r, f"Repo {owner}/{name}")
        return _info(r.json())
    except GitHubError as e:
        if "not found" in str(e):
            raise
        return RepoInfo(owner=owner, name=name)
    except httpx.HTTPError:
        return RepoInfo(owner=owner, name=name)
