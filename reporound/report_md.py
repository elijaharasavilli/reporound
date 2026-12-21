"""Markdown exports: a review as a fix checklist (paste into a GitHub issue), an interview as notes."""
from __future__ import annotations

from datetime import datetime

from .interview import KIND_LABEL

SEV = {"high": "🔴 High", "medium": "🟠 Medium", "low": "🟡 Low"}


def _when(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%d %b %Y, %H:%M")


def review_markdown(r: dict) -> str:
    d = r["data"]
    out = [f"# Repo Review: {d['repo']}", "", f"**Score: {d['score']}/100 ({d['grade']})** · reviewed {_when(r['created'])}"]
    if d.get("previous_score") is not None:
        diff = d["score"] - d["previous_score"]
        out[-1] += f" · {'+' if diff >= 0 else ''}{diff} since last review"
    out += ["", "| Category | Score |", "|---|---|"]
    out += [f"| {k} | {v['score']:g}/{v['max']} |" for k, v in d["categories"].items()]
    ai = d.get("ai") or {}
    if ai.get("verdict"):
        out += ["", "## Interviewer's impression", "", ai["verdict"]]
        if ai.get("best_part"):
            out += ["", f"**Best part:** {ai['best_part']}"]
    if d.get("strengths"):
        out += ["", "## What's already good", ""] + [f"- ✅ {s}" for s in d["strengths"]]
    out += ["", "## Fix list (most important first)", ""]
    for f in d["findings"]:
        out.append(f"- [ ] **{f['title']}** ({SEV[f['severity']]}, {f['category']})  ")
        out.append(f"  {f['detail']}  ")
        out.append(f"  **Fix:** {f['fix']}" + (f"  \n  Where: {', '.join('`' + w + '`' for w in f['where'][:4])}" if f["where"] else ""))
    if ai.get("drawbacks"):
        out += ["", "## Code drawbacks found by the AI reviewer", ""]
        for x in ai["drawbacks"]:
            out.append(f"- [ ] **{x['title']}** ({SEV.get(x['severity'], x['severity'])}) `{x['file']}`  ")
            out.append(f"  {x['why']}  \n  **Fix:** {x['fix']}")
    if ai.get("missing"):
        out += ["", "## Missing pieces", ""] + [f"- {m}" for m in ai["missing"]]
    if ai.get("interview_questions"):
        out += ["", "## Questions an interviewer will ask", ""] + [f"1. {q}" for q in ai["interview_questions"]]
    out += ["", "_Made with RepoRound_"]
    return "\n".join(out) + "\n"


def interview_markdown(s: dict) -> str:
    rep = s.get("report") or {}
    out = [f"# Mock interview: {', '.join(s['repos'])}", "", f"{s.get('round_label', s['round'])} · {_when(s['created'])}"]
    if rep:
        out += ["", f"**Overall: {rep.get('overall', 0)}/100 · {rep.get('verdict', '')}**", "", rep.get("summary", "")]
        scores = [(k, rep.get(k)) for k in ("technical", "communication", "problem_solving", "ownership") if rep.get(k) is not None]
        if scores:
            out += ["", " · ".join(f"{k.replace('_', ' ').title()} {v}/10" for k, v in scores)]
        for title, key in (("Strengths", "strengths"), ("Improve", "improve")):
            if rep.get(key):
                out += ["", f"## {title}", ""] + [f"- {x}" for x in rep[key]]
        if rep.get("study_plan"):
            out += ["", "## Study plan", ""] + [f"- **{p['topic']}**: {p['why']} Practice: {p['practice']}" for p in rep["study_plan"]]
    out += ["", "## Questions", ""]
    for i, q in enumerate(s["questions"], 1):
        e = q.get("eval") or {}
        out += [f"### {i}. [{KIND_LABEL.get(q['kind'], q['kind'])}] {q['text']}", ""]
        if q.get("answer") is not None:
            out += [f"**My answer:** {q['answer'] or '(skipped)'}", ""]
        if e:
            out += [f"**Score:** {e.get('score')}/10 {e.get('verdict', '')}", "", e.get("feedback", "")]
            if e.get("model_answer"):
                out += ["", f"**Strong answer:** {e['model_answer']}"]
        out.append("")
    return "\n".join(out) + "\n"
