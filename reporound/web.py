"""The web app: FastAPI JSON API + the single-page UI in static/."""
from __future__ import annotations

import json
import os
import re
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .github import TOKEN, GitHubError, parse_repo, parse_user
from .public import COOKIE, YEAR, ai_budget, client_ip, is_public, profile_limit, visitor_of
from .interview import KIND_LABEL, ROUNDS
from .compare import compare_markdown
from .pdf import available as pdf_ready
from .pdf import review_pdf
from .plan import fix_plan, plan_markdown
from .prompts import prompts_markdown, review_prompts
from .report_md import interview_markdown, review_markdown
from .resume import pdf_text
from .service import App
from .simple import CODES

STATIC = Path(__file__).parent / "static"
LANGUAGES = ["English", "Telugu", "Hindi", "Tamil", "Kannada", "Malayalam", "Marathi", "Bengali"]


class ReviewIn(BaseModel):
    target: str = Field(min_length=1, max_length=300)  # repo link, owner/repo, username, or a local folder
    mode: str = "auto"  # auto | repo | user | local
    use_ai: bool = True
    language: str = "English"
    limit: int = Field(30, ge=1, le=50)


class FriendIn(BaseModel):
    you: str = Field(min_length=1, max_length=300)
    friend: str = Field(min_length=1, max_length=300)
    language: str = "English"


class StartIn(BaseModel):
    review_ids: list[str] = Field(min_length=1, max_length=3)
    round: str = "mixed"
    length: str = "standard"
    level: str = "fresher"
    language: str = "English"
    resume_text: str = Field("", max_length=20000)


class AnswerIn(BaseModel):
    qid: str
    answer: str = Field("", max_length=6000)
    seconds: float = 0


class ScoreIn(BaseModel):
    qid: str
    score: int = Field(ge=0, le=10)


class QidIn(BaseModel):
    qid: str


def public_session(s: dict) -> dict:
    """Hide the 'strong answer' checklist until a question is answered (no peeking)."""
    out = dict(s)
    out["questions"] = [q if q.get("eval") else {k: v for k, v in q.items() if k != "ideal"} for q in s["questions"]]
    for q in out["questions"]:
        q["kind_label"] = KIND_LABEL.get(q["kind"], q["kind"])
    return out


router = APIRouter()


def core(request: Request) -> App:
    return request.app.state.core


def visitor(request: Request) -> str:
    """The anonymous number of this visitor. Empty on your own computer, where everything is yours."""
    return getattr(request.state, "visitor", "")


def ai_left(request: Request) -> bool:
    """Online the AI keys are shared. When today's part is used up the review still works, without the AI notes."""
    if not is_public():
        return True
    peer = request.client.host if request.client else None
    return request.app.state.ai_budget.take(client_ip(request.headers, peer))


def my_session(sid: str, request: Request) -> str:
    """Online an interview (with the answers and the resume in it) opens only for the visitor who gave it."""
    if is_public() and sid not in core(request).store.owned(visitor(request), "session"):
        raise HTTPException(404, "Interview not found.")
    return sid


def guard(fn, *a, **kw):
    """Turn expected problems (bad input, GitHub errors) into a clear 400 message for the page."""
    try:
        return fn(*a, **kw)
    except (ValueError, GitHubError) as e:
        raise HTTPException(400, str(e)) from e


def detect_mode(target: str, mode: str) -> str:
    if mode != "auto":
        return mode
    if not is_public() and Path(target).expanduser().is_dir() and (":" in target[:3] or target.startswith(("/", "~", "."))):
        return "local"
    bare = target.replace("https://", "").replace("http://", "").replace("github.com/", "").strip("/")
    return "repo" if "/" in bare else "user"


def _found(item, what: str):
    if not item:
        raise HTTPException(404, f"{what} not found.")
    return item


@router.get("/api/status")
def status(c: App = Depends(core)):
    return {"version": __version__, "ai": c.ai.enabled, "providers": [p.name for p in c.cfg.providers],
            "github_token": bool(c.cfg.github_token), "token_refused": TOKEN["refused"], "local_allowed": not is_public(), "public": is_public(), "languages": LANGUAGES, "simple": list(CODES), "pdf": pdf_ready(),
            "rounds": {k: v[0] for k, v in ROUNDS.items()}}


@router.post("/api/review")
def start_review(body: ReviewIn, request: Request, c: App = Depends(core)):
    t = body.target.strip()
    mode = detect_mode(t, body.mode)
    use_ai = body.use_ai and c.ai.enabled and ai_left(request)
    common = {"use_ai": use_ai, "language": body.language, "visitor": visitor(request)}
    note = "Today's free AI reviews are used up, so this one has no AI notes. The score is the same." if body.use_ai and c.ai.enabled and not use_ai else ""
    if mode == "local":
        if is_public():
            raise HTTPException(400, "Reviewing local folders only works when you run RepoRound on your own computer.")
        return {"job": c.start_job("local", path=t, **common), "mode": mode}
    if mode == "repo":
        guard(parse_repo, t)
        return {"job": c.start_job("repo", ref=t, **common), "mode": mode, "note": note}
    guard(parse_user, t)
    limits = {"limit": min(body.limit, profile_limit()), "ai_limit": 1} if is_public() else {"limit": body.limit}
    return {"job": c.start_job("user", user=t, **limits, **common), "mode": "user", "note": note}


@router.post("/api/friend")
def start_friend(body: FriendIn, request: Request, c: App = Depends(core)):
    """Two repos, or two people. Only public repos, and the rules only, so both sides are measured the same way."""
    you, friend = body.you.strip(), body.friend.strip()
    repos = [detect_mode(x, "auto") == "repo" for x in (you, friend)]
    if repos[0] != repos[1]:
        raise HTTPException(400, "Give two repos (name/repo) or two GitHub names, not one of each.")
    parse = parse_repo if repos[0] else parse_user
    a, b = (guard(parse, x) for x in (you, friend))
    if str(a).lower() == str(b).lower():
        raise HTTPException(400, "Both are the same. Write your friend's name in the second field.")
    limit = 4 if is_public() else 8
    return {"job": c.start_job("friend", you=you, friend=friend, repos=repos[0], limit=limit, language=body.language, visitor=visitor(request))}


@router.get("/api/jobs/{jid}")
def job(jid: str, c: App = Depends(core)):
    j = c.job(jid)
    if not j:
        raise HTTPException(404, "Job not found (the server may have restarted). Start again.")
    return j


@router.get("/api/reviews")
def reviews(request: Request, c: App = Depends(core)):
    return c.store.reviews(only=c.store.owned(visitor(request), "review") if is_public() else None)


@router.get("/api/reviews/{rid}")
def review(rid: str, c: App = Depends(core)):
    r = _found(c.store.review(rid), "Review")
    r.pop("digest", None)
    return r


@router.get("/api/reviews/{rid}/markdown", response_class=PlainTextResponse)
def review_md(rid: str, c: App = Depends(core)):
    return review_markdown(_found(c.store.review(rid), "Review"))


@router.get("/api/reviews/{rid}/prompts")
def review_fix_prompts(rid: str, c: App = Depends(core)):
    return review_prompts(_found(c.store.review(rid), "Review"))


@router.get("/api/reviews/{rid}/prompts.md", response_class=PlainTextResponse)
def review_fix_prompts_md(rid: str, c: App = Depends(core)):
    return prompts_markdown(_found(c.store.review(rid), "Review"))


@router.get("/api/reviews/{rid}/compare")
def review_compare(rid: str, c: App = Depends(core)):
    """Before/after with the previous review of the same repo. {"first": true} when there is none."""
    return guard(c.compare_with_previous, rid) or {"first": True}


@router.get("/api/reviews/{rid}/compare.md", response_class=PlainTextResponse)
def review_compare_md(rid: str, c: App = Depends(core)):
    cmp = guard(c.compare_with_previous, rid)
    if not cmp:
        raise HTTPException(404, "This is the first review of this repo, so there is nothing to compare yet.")
    return compare_markdown(cmp)


@router.get("/api/reviews/{rid}/plan")
def review_plan(rid: str, language: str = "English", c: App = Depends(core)):
    return fix_plan(_found(c.store.review(rid), "Review")["data"], language)


@router.get("/api/reviews/{rid}/plan.md", response_class=PlainTextResponse)
def review_plan_md(rid: str, c: App = Depends(core)):
    r = _found(c.store.review(rid), "Review")
    return plan_markdown(r["repo"], fix_plan(r["data"]))


@router.get("/api/reviews/{rid}/journey")
def review_journey(rid: str, c: App = Depends(core)):
    return guard(c.journey, rid)


@router.get("/api/reviews/{rid}/report.pdf")
def review_as_pdf(rid: str, language: str = "English", c: App = Depends(core)):
    r = _found(c.store.review(rid), "Review")
    if not pdf_ready():
        raise HTTPException(501, 'PDF needs two more packages: pip install "reporound[pdf]"')
    name = re.sub(r"[^A-Za-z0-9._-]", "-", r["repo"].split("/")[-1])
    return Response(review_pdf(r, fix_plan(r["data"], language), language), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="reporound-{name}.pdf"'})


@router.post("/api/resume")
async def resume(file: UploadFile = File(...)):
    data = await file.read(5_000_001)
    if len(data) > 5_000_000:
        raise HTTPException(400, "PDF is over 5 MB.")
    is_pdf = (file.filename or "").lower().endswith(".pdf") or data[:4] == b"%PDF"
    text = guard(pdf_text, data) if is_pdf else data.decode("utf-8", errors="ignore")
    if len(text.strip()) < 50:
        raise HTTPException(400, "Couldn't find text in this file. If it's a scanned PDF, paste the text instead.")
    return {"text": text[:20000]}


@router.post("/api/interviews")
def start(body: StartIn, request: Request, c: App = Depends(core)):
    if c.ai.enabled and not ai_left(request):
        raise HTTPException(429, "Today's free AI interviews are used up. Come back tomorrow, or run RepoRound on your own computer with a free key.")
    lang = body.language if body.language in LANGUAGES else "English"
    s = guard(c.start_interview, body.review_ids, body.round, body.length, body.level, lang, body.resume_text)
    if visitor(request):
        c.store.own(visitor(request), "session", s["id"])
    return public_session(s)


@router.get("/api/interviews")
def sessions(request: Request, c: App = Depends(core)):
    return c.store.sessions(only=c.store.owned(visitor(request), "session") if is_public() else None)


@router.get("/api/interviews/{sid}")
def session(sid: str = Depends(my_session), c: App = Depends(core)):
    return public_session(_found(c.store.session(sid), "Interview"))


@router.get("/api/interviews/{sid}/markdown", response_class=PlainTextResponse)
def session_md(sid: str = Depends(my_session), c: App = Depends(core)):
    return interview_markdown(_found(c.store.session(sid), "Interview"))


@router.post("/api/interviews/{sid}/answer")
def answer(body: AnswerIn, sid: str = Depends(my_session), c: App = Depends(core)):
    return public_session(guard(c.answer, sid, body.qid, body.answer, body.seconds))


@router.post("/api/interviews/{sid}/self-score")
def self_score(body: ScoreIn, sid: str = Depends(my_session), c: App = Depends(core)):
    return public_session(guard(c.self_score, sid, body.qid, body.score))


@router.post("/api/interviews/{sid}/skip")
def skip(body: QidIn, sid: str = Depends(my_session), c: App = Depends(core)):
    return public_session(guard(c.skip, sid, body.qid))


@router.post("/api/interviews/{sid}/finish")
def finish(sid: str = Depends(my_session), c: App = Depends(core)):
    return public_session(guard(c.finish, sid))


@router.delete("/api/interviews/{sid}")
def delete(sid: str = Depends(my_session), c: App = Depends(core)):
    c.store.delete_session(sid)
    return {"ok": True}


@router.get("/health")
def health():
    return {"ok": True}


@router.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


class RateLimit:
    """Per-IP limit on POST requests (N per minute), so a public copy can't be spammed."""

    def __init__(self, per_min: int):
        self.per_min = per_min
        self.hits: dict[str, deque] = defaultdict(deque)

    async def __call__(self, request: Request, call_next):
        if request.method == "POST" and self.per_min > 0:
            ip = client_ip(request.headers, request.client.host if request.client else None)
            q, now = self.hits[ip], time.monotonic()
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= self.per_min:
                return JSONResponse({"detail": "Too many requests. Wait a minute."}, status_code=429)
            q.append(now)
        return await call_next(request)


EXAMPLE = Path(__file__).with_name("example.json")


def add_example(store) -> None:
    """A finished review to look at before trying your own. The free server forgets everything, so it is added at every start."""
    if EXAMPLE.exists():
        e = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        store.save_review(e["id"], e["repo"], e["score"], e["data"], e["digest"], e["stack"], e["created"])


async def remember_visitor(request: Request, call_next):
    """Give each browser an anonymous number, so people see their own work and nobody else's."""
    if not is_public():
        return await call_next(request)
    request.state.visitor, new = visitor_of(request.cookies)
    response = await call_next(request)
    if new and request.url.path.startswith("/api/"):
        response.set_cookie(COOKIE, request.state.visitor, max_age=YEAR, httponly=True, samesite="lax",
                            secure=request.headers.get("x-forwarded-proto", request.url.scheme) == "https")
    return response


class FreshFiles(StaticFiles):
    """Browsers may keep these files, but must ask if there is a newer one, so nobody sees an old page after an update."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def create_app(app_state: App | None = None) -> FastAPI:
    api = FastAPI(title="RepoRound", version=__version__, docs_url="/api/docs")
    api.state.core = app_state or App()
    api.state.ai_budget = ai_budget()
    if is_public():
        add_example(api.state.core.store)
    api.middleware("http")(remember_visitor)
    api.middleware("http")(RateLimit(int(os.environ.get("REPOROUND_RATE_PER_MIN", "40"))))
    api.include_router(router)
    api.mount("/static", FreshFiles(directory=STATIC), name="static")
    return api
