"""Glue: download → scan → review → AI code review → save. Used by both the web app and the CLI."""
from __future__ import annotations

import shutil
import tempfile
import threading
import time
import uuid
from dataclasses import asdict
from pathlib import Path

from . import __version__, github
from .config import Settings, settings
from .download import download
from .digest import build as build_digest
from .friend import compare_friends, proud
from .interview import Interviewer, RepoContext
from .llm import AI
from .public import Queue, is_public
from .resume import check as resume_check
from .review import Review, review
from .scan import scan
from .store import Store
from .verify import verify_drawbacks


def ai_code_review(ai: AI, digest: str, rv: Review, language: str = "English", paths: list[str] | None = None,
                   read=None) -> dict | None:
    """The part static checks can't do: an AI senior engineer reads the code and lists real drawbacks."""
    system = ("You are a strict but kind senior engineer reviewing a student's GitHub repo before job interviews. "
              "Static checks already found the problems listed in the digest; do NOT repeat them. Find what only a human "
              "reviewer finds: design and architecture problems, missing validation, weak error handling, race conditions, "
              "unclear naming, missing pieces a real product needs, and things an interviewer will attack. Every point must "
              "name a real file (and function if possible) from the code shown. Never invent files.\n"
              f"Write in simple {language} (technical words in English).\n"
              "Return JSON: {\"verdict\":\"2 sentences: overall impression as an interviewer\","
              "\"drawbacks\":[{\"title\":\"short\",\"file\":\"path\",\"function\":\"name or empty\","
              "\"evidence\":\"1-3 lines copied EXACTLY from the code shown that prove it\",\"severity\":\"high|medium|low\",\"why\":\"1-2 sentences\","
              "\"fix\":\"1-2 sentences, concrete\"}],\"missing\":[\"things a real product of this kind usually has but this repo lacks\"],"
              "\"interview_questions\":[\"3 questions an interviewer will surely ask after seeing this code\"],"
              "\"best_part\":\"the most impressive thing in this code, 1 sentence\"}\n4-7 drawbacks, 2-4 missing.")
    r = ai.chat_json(system, digest, max_tokens=2500, required=("drawbacks",))
    if not r:
        return None
    d = r.data
    known = set(paths or [])
    drawbacks = []
    for x in (d.get("drawbacks") or [])[:8]:
        if not isinstance(x, dict) or not x.get("title"):
            continue
        sev = x.get("severity") if x.get("severity") in ("high", "medium", "low") else "medium"
        f = str(x.get("file") or "")
        drawbacks.append({"title": str(x["title"])[:140], "file": f[:200], "file_seen": (f.split(":")[0].strip("`/ ") in known) if known else True,
                          "severity": sev, "why": str(x.get("why", ""))[:500], "fix": str(x.get("fix", ""))[:500],
                          "function": str(x.get("function") or "")[:120], "evidence": str(x.get("evidence") or "")[:600]})
    # Second look: every claim is checked against the real code; false ones are removed.
    checked = verify_drawbacks(ai, drawbacks, read) if read else {"kept": drawbacks, "dropped": [], "checked": False}
    drawbacks = checked["kept"]
    for x in drawbacks:
        x.pop("evidence", None)
    return {"verdict": str(d.get("verdict", ""))[:600], "drawbacks": drawbacks,
            "checked": checked["checked"], "dropped": checked["dropped"],
            "missing": [str(x)[:200] for x in (d.get("missing") or [])][:5],
            "interview_questions": [str(x)[:300] for x in (d.get("interview_questions") or [])][:4],
            "best_part": str(d.get("best_part", ""))[:300], "by": f"{r.provider}:{r.model}"}


class App:
    def __init__(self, cfg: Settings | None = None, ai: AI | None = None, store: Store | None = None,
                 http_client=None):
        self.cfg = cfg or settings()
        self.ai = ai or AI(self.cfg)
        self.store = store or Store(self.cfg.data_dir / "reporound.db")
        self.interviewer = Interviewer(self.ai)
        self.http_client = http_client  # injectable for tests
        self.jobs: dict[str, dict] = {}
        self.queue = Queue()
        self.lock = threading.Lock()

    # ------------------------------------------------------------ reviews
    def _finish_review(self, path: Path, info: github.RepoInfo, use_ai: bool, language: str) -> dict:
        s = scan(path, self.cfg.max_files)
        rv = review(s, info)
        dg = build_digest(s, rv)
        if use_ai and self.ai.enabled:
            ai = ai_code_review(self.ai, dg.text, rv, language, s.all_paths, read=s.text)
            if ai:
                rv.ai_summary = ai["verdict"]
        else:
            ai = None
        data = rv.to_dict()
        data["ai"] = ai
        data["stack"] = dg.stack
        data["key_files"] = dg.key_files
        data["info"] = asdict(info)
        data["version"] = __version__  # which RepoRound made this review (old servers keep old rules)
        rid = uuid.uuid4().hex[:12]
        prev = self.store.latest_review(rv.repo)
        data["previous_score"] = prev["score"] if prev else None
        data["previous_id"] = prev["id"] if prev else None
        self.store.save_review(rid, rv.repo, rv.score, data, dg.text, dg.stack)
        return {"id": rid, "repo": rv.repo, "score": rv.score, "data": data}

    def review_repo(self, ref: str, use_ai: bool = True, language: str = "English", info: github.RepoInfo | None = None) -> dict:
        owner, name = github.parse_repo(ref)
        info = info or github.repo_info(owner, name, self.cfg.github_token, client=self.http_client)
        owner, name = info.owner or owner, info.name or name
        if is_public():
            if info.private:  # the token of the server can see it, the visitor must not
                raise github.GitHubError(f"Repo {owner}/{name} not found. Check the spelling, and that it is public.")
            known = self._still_right(info, use_ai)
            if known:
                return known
        tmp = Path(tempfile.mkdtemp(prefix="reporound-"))
        try:
            path = download(owner, name, tmp / "code", "" if is_public() else self.cfg.github_token, self.cfg.max_repo_mb)
            return self._finish_review(path, info, use_ai, language)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _still_right(self, info: github.RepoInfo, use_ai: bool) -> dict | None:
        """Somebody reviewed exactly this code before, with these rules: no need to do it again."""
        old = self.store.latest_review(info.full_name)
        if not old or not info.pushed_at or old["data"]["info"].get("pushed_at") != info.pushed_at:
            return None
        if old["data"].get("version") != __version__ or (use_ai and not old["data"].get("ai")):
            return None
        return {"id": old["id"], "repo": old["repo"], "score": old["score"], "data": old["data"]}

    def review_local(self, folder: str, use_ai: bool = True, language: str = "English") -> dict:
        p = Path(folder).expanduser().resolve()
        if not p.is_dir():
            raise github.GitHubError(f"Folder not found: {folder}")
        return self._finish_review(p, github.RepoInfo(owner="local", name=p.name), use_ai, language)

    def compare_with_previous(self, rid: str) -> dict | None:
        """What changed since the review before this one (None if this is the first review of the repo)."""
        from .compare import compare
        r = self.store.review(rid)
        if not r:
            raise ValueError("Review not found.")
        pid = r["data"].get("previous_id")
        prev = (self.store.review(pid) if pid else None) or self.store.previous_review(r)
        return compare(prev, r) if prev else None

    def journey(self, rid: str) -> dict:
        """From the very first review of this repo to this one, for the before and after card."""
        from .compare import compare
        r = self.store.review(rid)
        if not r:
            raise ValueError("Review not found.")
        first = self.store.first_review(r["repo"])
        if not first or first["id"] == rid or first["created"] >= r["created"]:
            return {"first": True}
        versions = [x["data"].get("version", "") for x in (first, r)]
        changed = compare(first, r)
        return {**changed, "proud": proud(changed["fixed"]), "days": int((r["created"] - first["created"]) // 86400), "versions": versions, "new_rules": versions[0] != versions[1]}

    def portfolio(self, results: list[dict]) -> dict:
        """Across all repos: average score, what to pin on your profile, what to fix first."""
        ok = [r for r in results if "score" in r]
        if not ok:
            return {}
        ranked = sorted(ok, key=lambda r: -r["score"])
        fixes = []
        for r in ranked[:4]:
            for f in r["data"]["findings"][:6]:
                if f["severity"] == "high":
                    fixes.append({"repo": r["repo"], "title": f["title"], "fix": f["fix"], "cost": f["cost"]})
        fixes.sort(key=lambda f: -f["cost"])
        return {"average": round(sum(r["score"] for r in ok) / len(ok)), "count": len(ok),
                "pin": [r["repo"] for r in ranked if r["score"] >= 55][:4], "hide": [r["repo"] for r in ranked if r["score"] < 40][:6],
                "fix_first": fixes[:6],
                "secrets": [r["repo"] for r in ok if any(f["id"] in ("secrets", "env-committed") for f in r["data"]["findings"])]}

    # ------------------------------------------------------------ background jobs (the web app polls these)
    def start_job(self, kind: str, visitor: str = "", **kw) -> str:
        jid = uuid.uuid4().hex[:10]
        job = {"id": jid, "kind": kind, "status": "running", "done": 0, "total": 1, "current": "", "results": [],
               "error": "", "started": time.time(), "visitor": visitor}
        with self.lock:
            self.jobs[jid] = job
            if len(self.jobs) > 200:
                for k in sorted(self.jobs, key=lambda k: self.jobs[k]["started"])[:50]:
                    self.jobs.pop(k, None)
        threading.Thread(target=self._wait_and_run, args=(job, kind, kw), daemon=True).start()
        return jid

    def _wait_and_run(self, job: dict, kind: str, kw: dict) -> None:
        if not is_public():
            return self._run_job(job, kind, kw)
        job["current"] = "a free place, other reviews are running"
        with self.queue:
            self._run_job(job, kind, kw)

    def _run_job(self, job: dict, kind: str, kw: dict) -> None:
        try:
            if kind == "repo":
                job["current"] = kw["ref"]
                r = self.review_repo(kw["ref"], kw.get("use_ai", True), kw.get("language", "English"))
                job["results"].append(self.brief(r))
            elif kind == "local":
                job["current"] = kw["path"]
                job["results"].append(self.brief(self.review_local(kw["path"], kw.get("use_ai", True), kw.get("language", "English"))))
            elif kind == "user":
                repos = github.list_repos(kw["user"], self.cfg.github_token, kw.get("forks", False), client=self.http_client)
                active = [r for r in repos if not r.archived and not r.is_profile_page]
                repos = active[: kw.get("limit", 12)]
                job["left_out"] = [r.full_name for r in active[len(repos):]]
                job["total"] = max(len(repos), 1)
                if not repos:
                    raise github.GitHubError(f"{kw['user']} has no public repos (forks are skipped).")
                full = []
                for info in repos:
                    job["current"] = info.full_name
                    try:
                        # AI review only for the top repos, to stay inside free AI limits
                        r = self.review_repo(info.full_name, kw.get("use_ai", True) and len(full) < kw.get("ai_limit", 5),
                                             kw.get("language", "English"), info=info)
                        full.append(r)
                        job["results"].append(self.brief(r))
                    except github.GitHubError as e:
                        job["results"].append({"repo": info.full_name, "error": str(e)})
                    job["done"] += 1
                job["portfolio"] = self.portfolio(full)
            elif kind == "friend":
                self._run_friend(job, kw)
            job["status"] = "done"
            job["done"] = job["total"]
        except github.GitHubError as e:
            job["status"], job["error"] = "error", str(e)
        except Exception as e:  # noqa: BLE001 - the page must always get an answer
            job["status"], job["error"] = "error", f"Something went wrong: {type(e).__name__}: {e}"[:400]

    def _run_friend(self, job: dict, kw: dict) -> None:
        """Both sides are read the same way: the same rules, no AI, the repos pushed last."""
        sides = [[github.repo_info(*github.parse_repo(x), self.cfg.github_token, client=self.http_client)] if kw["repos"] else
                 self._active(x)[: kw.get("limit", 8)] for x in (kw["you"], kw["friend"])]
        job["total"] = sum(len(s) for s in sides)
        done = []
        for name, infos in zip((kw["you"], kw["friend"]), sides, strict=True):
            reviews = []
            for info in infos:
                job["current"] = info.full_name
                try:
                    reviews.append(self.review_repo(info.full_name, False, info=info))
                except github.GitHubError:
                    job["left_out"] = [*job.get("left_out", []), info.full_name]
                job["done"] += 1
            if not reviews:
                raise github.GitHubError(f"{name} has no public repos that could be read.")
            done.append((infos[0].full_name if kw["repos"] else infos[0].owner, reviews))
        job["results"] = [self.brief(r) for _, reviews in done for r in reviews]
        job["friend"] = compare_friends(done[0], done[1], kw.get("language", "English"))

    def _active(self, user: str) -> list[github.RepoInfo]:
        """A user's own projects: no forks, no archived ones, not the profile page."""
        repos = [r for r in github.list_repos(user, self.cfg.github_token, client=self.http_client) if not r.archived and not r.is_profile_page]
        if not repos:
            raise github.GitHubError(f"{user} has no public repos (forks are skipped).")
        return repos

    @staticmethod
    def brief(r: dict) -> dict:
        d = r["data"]
        return {"id": r["id"], "repo": r["repo"], "score": r["score"], "grade": d["grade"], "previous_score": d.get("previous_score"),
                "high": sum(1 for f in d["findings"] if f["severity"] == "high"), "issues": len(d["findings"]),
                "description": d["info"].get("description", ""), "stack": d.get("stack", [])[:6],
                "language": d["stats"].get("main_language", "")}

    def job(self, jid: str) -> dict | None:
        """What the page may know about a job. Its results belong to the visitor who started it."""
        j = self.jobs.get(jid)
        if not j:
            return None
        if j["visitor"]:
            for r in j["results"]:
                if r.get("id"):
                    self.store.own(j["visitor"], "review", r["id"])
        return {k: v for k, v in j.items() if k != "visitor"}

    # ------------------------------------------------------------ interviews
    def contexts(self, review_ids: list[str]) -> list[RepoContext]:
        out = []
        for rid in review_ids[:3]:
            r = self.store.review(rid)
            if r:
                out.append(RepoContext(r["repo"], r["digest"], r["data"]["findings"], r["stack"], r["data"]["stats"]))
        return out

    def start_interview(self, review_ids: list[str], round_type: str = "mixed", length: str = "standard",
                        level: str = "fresher", language: str = "English", resume_text: str = "") -> dict:
        ctxs = self.contexts(review_ids)
        if not ctxs:
            raise ValueError("Review at least one repo first, then start the interview.")
        rc = None
        if resume_text.strip():
            rc = resume_check(resume_text, {c.repo: c.stack for c in ctxs}, {c.repo: c.stats.get("tests", 0) for c in ctxs}).to_dict()
        s = self.interviewer.start(ctxs, round_type, length, level, language, rc)
        s["review_ids"] = review_ids[:3]
        self.store.save_session(s)
        return s

    def _session(self, sid: str) -> dict:
        s = self.store.session(sid)
        if not s:
            raise ValueError("Interview not found.")
        return s

    def answer(self, sid: str, qid: str, text: str, seconds: float = 0) -> dict:
        s = self._session(sid)
        ctxs = {c.repo: c for c in self.contexts(s.get("review_ids", []))}
        self.interviewer.answer(s, qid, text, ctxs, seconds)
        self.store.save_session(s)
        return s

    def self_score(self, sid: str, qid: str, score: int) -> dict:
        s = self._session(sid)
        self.interviewer.self_score(s, qid, score)
        self.store.save_session(s)
        return s

    def skip(self, sid: str, qid: str) -> dict:
        s = self._session(sid)
        self.interviewer.skip(s, qid)
        self.store.save_session(s)
        return s

    def finish(self, sid: str) -> dict:
        s = self._session(sid)
        if s["status"] != "done":
            self.interviewer.finish(s)
            self.store.save_session(s)
        return s
