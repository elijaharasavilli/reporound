"""Fix prompts: one ready-to-paste instruction per finding, for a coding agent (Claude Code, Cursor, Copilot, Codex).

A fix prompt says what is wrong, exactly where, how to fix it, what not to touch, and how the agent can prove
the fix worked (run the project's tests, then RepoRound again). Works without any AI key.
"""
from __future__ import annotations

# Findings fixed on GitHub's website, not in code: these get plain steps instead of an agent prompt.
MANUAL = {"no-description", "no-topics", "no-live-demo", "stale", "is-fork", "no-code"}

SECURITY_NOTE = ("This is about a secret. Do not print, copy or move the secret value anywhere. "
                 "Revoking the old key is my job; you only change the code.")


def _where(where: list[str]) -> str:
    # "a.py:3 = b.py:9" means the same code in two places: keep both.
    return "\n".join(f"- {w.replace(' = ', ' (same code as ') + ')' if ' = ' in w else w}" for w in where[:5]) \
        if where else "- (anywhere in the repo; search for it)"


def _check(repo: str, local: bool) -> str:
    target = "." if local or repo.startswith("local/") else repo
    return (f"1. Run the project's own tests. They must still pass.\n"
            f"2. Run `reporound review {target} --no-ai` and check this item is no longer in the fix list.")


def manual_steps(repo: str, f: dict) -> str:
    """A finding you fix yourself on GitHub (topics, description, live link): steps, not a prompt."""
    return (f"Do this yourself on GitHub ({repo.removeprefix('local/')}). It's a setting, not a code change.\n\n"
            f"Problem: {f.get('title', '')}\n{f.get('detail', '')}\n\nHow: {f.get('fix', '')}\n")


def finding_prompt(repo: str, f: dict, local: bool = False) -> str:
    """One finding from the static review → a prompt for a coding agent."""
    if f.get("id") in MANUAL:
        return manual_steps(repo, f)
    secret = f.get("id") in ("secrets", "env-committed")
    parts = [
        f"Fix one problem in this repository ({repo.removeprefix('local/')}).",
        "",
        f"Problem ({f.get('severity', 'medium')} priority, {f.get('category', '')}): {f.get('title', '')}",
        f.get("detail", ""),
        "",
        "Where:",
        _where(f.get("where") or []),
        "",
        f"How to fix: {f.get('fix', '')}",
        "",
        "Rules:",
        "- Make the smallest change that fixes this problem. Don't refactor other code.",
        "- Keep public functions, routes and command names the same.",
        "- If you change behaviour, add or update a test for it in the repo's existing test style.",
    ]
    if secret:
        parts.append(f"- {SECURITY_NOTE}")
    parts += ["", "When you're done, check your work:", _check(repo, local),
              "", "Then show me the diff and a one line summary of what changed."]
    return "\n".join(p for p in parts if p is not None).strip() + "\n"


def drawback_prompt(repo: str, x: dict, local: bool = False) -> str:
    """One drawback from the AI reviewer → a prompt. The AI may be wrong, so the agent must confirm first."""
    parts = [
        f"A code reviewer flagged this in {repo.removeprefix('local/')}. First confirm it is real by reading the code. "
        "If it is not real, stop and tell me why.",
        "",
        f"Problem ({x.get('severity', 'medium')} priority): {x.get('title', '')}",
        f"File: {x.get('file') or '(not given)'}",
        x.get("why", ""),
        "",
        f"Suggested fix: {x.get('fix', '')}",
        "",
        "Rules:",
        "- Smallest change that fixes it. Keep the public API the same.",
        "- Add a test that fails before your change and passes after it.",
        "",
        "When you're done, check your work:",
        _check(repo, local),
        "",
        "Then show me the diff and a one line summary of what changed.",
    ]
    return "\n".join(parts).strip() + "\n"


def review_prompts(r: dict) -> dict:
    """Prompts for every finding and AI drawback of a saved review, in the same order as the review."""
    d = r["data"]
    local = d["repo"].startswith("local/")
    ai = d.get("ai") or {}
    return {"findings": [finding_prompt(d["repo"], f, local) for f in d["findings"]],
            "drawbacks": [drawback_prompt(d["repo"], x, local) for x in ai.get("drawbacks", [])],
            "manual": [i for i, f in enumerate(d["findings"]) if f.get("id") in MANUAL]}


def prompts_markdown(r: dict) -> str:
    """All prompts as one file (FIX-PROMPTS.md): give your coding agent one section at a time."""
    d = r["data"]
    p = review_prompts(r)
    out = [f"# Fix prompts: {d['repo'].removeprefix('local/')}", "",
           f"Score {d['score']}/100. Paste one prompt at a time into your coding agent "
           "(Claude Code, Cursor, Copilot, Codex), most important first.", ""]
    n = 0
    for f, text in zip(d["findings"], p["findings"], strict=True):
        if f.get("id") in MANUAL:
            continue
        n += 1
        out += [f"## {n}. {f['title']} ({f['severity']})", "", "```text", text.rstrip(), "```", ""]
    for x, text in zip((d.get("ai") or {}).get("drawbacks", []), p["drawbacks"], strict=True):
        n += 1
        out += [f"## {n}. {x['title']} (AI reviewer, {x['severity']})", "", "```text", text.rstrip(), "```", ""]
    manual = [f for f in d["findings"] if f.get("id") in MANUAL]
    if manual:
        out += ["## Do these yourself on GitHub (settings, not code)", ""]
        out += [f"- [ ] **{f['title']}**: {f['fix']}" for f in manual] + [""]
    if n == 0 and not manual:
        out += ["Nothing to fix. Nice work.", ""]
    return "\n".join(out)
