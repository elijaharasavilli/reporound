"""Second look at the AI reviewer's drawbacks: check each claim against the real code before showing it.

The first AI pass sees only a short digest of the repo, so it sometimes "finds" problems the code already
handles (a missing retry that is right there, a database the file never uses). Here every claim is sent back
with the code it points to, in ONE extra AI call, and the checker answers real / false / unsure.
False claims are removed (and counted), unsure ones are marked. If the check can't run, nothing changes.
"""
from __future__ import annotations

import re
from collections.abc import Callable

from .llm import AI

WINDOW = 30  # lines of code shown around the evidence
MAX_EXCERPT = 4000  # characters of code per claim
VERDICTS = ("real", "false", "unsure")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def find_line(text: str, evidence: str) -> int | None:
    """Line index where the evidence starts (whitespace ignored), or None if the code doesn't contain it."""
    lines = [ln for ln in (evidence or "").splitlines() if _norm(ln)]
    if not lines:
        return None
    first = _norm(lines[0])
    if len(first) < 6:
        return None
    for i, ln in enumerate(text.splitlines()):
        if first in _norm(ln):
            return i
    return None


def excerpt(text: str, evidence: str, function: str = "") -> tuple[str, bool]:
    """The code to judge the claim by, and whether the AI's quoted evidence was really found in the file."""
    lines = text.splitlines()
    at = find_line(text, evidence)
    found = at is not None
    if at is None and function:
        name = re.escape(function.split("(")[0].split(".")[-1].strip())
        if name:
            rx = re.compile(rf"\b(def|function|class|const|let|async function)\s+{name}\b|\b{name}\s*[:=]\s*(async\s*)?\(")
            at = next((i for i, ln in enumerate(lines) if rx.search(ln)), None)
    start = max(0, (at or 0) - WINDOW // 3)
    chunk = lines[start:start + WINDOW * 2] if at is not None else lines[:WINDOW * 4]
    out = "\n".join(f"{start + i + 1}: {ln}" for i, ln in enumerate(chunk))
    return out[:MAX_EXCERPT], found


SYSTEM = ("You double-check another reviewer's claims about a student's code. For each claim you get the real code it "
          "points to. Answer 'real' only if this code shows the problem. Answer 'false' if the code already handles it "
          "(for example the retry, the lock, the log line or the check is right there), or the claim describes something "
          "the code doesn't do or use. Answer 'unsure' if the code shown isn't enough to tell, or it is only a style opinion. "
          "Be strict and fair. Return JSON: {\"checks\": [{\"n\": 1, \"verdict\": \"real|false|unsure\", "
          "\"why\": \"one short sentence that points at the code\"}]} with one entry per claim.")


def _claims(drawbacks: list[dict], read: Callable[[str], str]) -> tuple[list[tuple[int, dict]], list[str]]:
    """The claims worth asking about, each with the code around it. Claims without code become 'unsure' at once."""
    asked: list[tuple[int, dict]] = []
    blocks: list[str] = []
    for d in drawbacks:
        path = d.get("file", "").split(":")[0].strip("`/ ")
        text = read(path) if path and d.get("file_seen", True) else ""
        if not text:
            d["check"] = "unsure"
            d["check_why"] = "The code this points to couldn't be found, so it couldn't be checked."
            continue
        code, found = excerpt(text, d.pop("evidence", ""), d.get("function", ""))
        d["evidence_found"] = found
        asked.append((len(asked) + 1, d))
        blocks.append(f"CLAIM {len(asked)}: {d['title']} ({d['severity']})\nFile: {path}\nWhy: {d.get('why', '')}\n"
                      f"Quoted code {'was found' if found else 'was NOT found'} in the file.\nCODE:\n{code}")
    return asked, blocks


UNUSED_CLAIM = re.compile(r"(?i)\b(never|not|isn't|without being)\s+(actually\s+)?(used|enforced|checked|called|referenced|applied)\b|\bunused\b")
NAME = re.compile(r"\b(?:[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+|[a-z]+(?:_[a-z0-9]+)+)\b")


def used_after_all(claim: dict, text: str) -> str:
    """'X is never used' can be answered without an AI: look for X. Returns where it is used, or ''."""
    title = claim.get("title", "")
    if not UNUSED_CLAIM.search(title):
        return ""
    for name in NAME.findall(title):
        uses = [i for i, ln in enumerate(text.splitlines(), 1)
                if re.search(rf"\b{name}\b", ln.split("#")[0]) and not re.match(rf"\s*(def\s+|class\s+|const\s+|let\s+)?{name}\b\s*(:[^=]*)?[=(]", ln)
                and not ln.lstrip().startswith(("import ", "from "))]
        if uses:
            return f"{name} is used on line {', '.join(map(str, uses[:4]))}."
    return ""


def _answers(checks: list) -> dict[int, tuple[str, str]]:
    out: dict[int, tuple[str, str]] = {}
    for c in checks:
        if not isinstance(c, dict) or str(c.get("verdict", "")).lower() not in VERDICTS:
            continue
        try:
            out[int(c.get("n"))] = (str(c["verdict"]).lower(), str(c.get("why", ""))[:300])
        except (TypeError, ValueError):
            continue
    return out


def verify_drawbacks(ai: AI, drawbacks: list[dict], read: Callable[[str], str]) -> dict:
    """Checks the drawbacks against the code. Returns {"kept": [...], "dropped": [...], "checked": bool}."""
    dropped = []
    for d in list(drawbacks):
        path = d.get("file", "").split(":")[0].strip("`/ ")
        where = used_after_all(d, read(path)) if path and d.get("file_seen", True) else ""
        if where:
            drawbacks.remove(d)
            dropped.append({"title": d["title"], "file": d.get("file", ""), "why": where})
    asked, blocks = _claims(drawbacks, read)
    reply = ai.chat_json(SYSTEM, "\n\n".join(blocks), max_tokens=1200, required=("checks",)) if asked else None
    if not reply or not isinstance(reply.data.get("checks"), list):
        for _n, d in asked:
            d.pop("evidence_found", None)
        return {"kept": drawbacks, "dropped": dropped, "checked": False}
    by_n = _answers(reply.data["checks"])
    for n, d in asked:
        verdict, why = by_n.get(n, ("unsure", "The checker didn't answer for this one."))
        if verdict == "real" and not d.pop("evidence_found", False):
            verdict = "unsure"  # a 'real' problem whose quoted code isn't in the file stays a maybe
        d["check"], d["check_why"] = verdict, why
        if verdict == "false":
            dropped.append({"title": d["title"], "file": d.get("file", ""), "why": why})
    return {"kept": [d for d in drawbacks if d.get("check") != "false"], "dropped": dropped, "checked": True}
