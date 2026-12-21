"""Compare two reviews of the same repo: what you fixed, what is new, and how each category moved."""
from __future__ import annotations


def _key(f: dict) -> str:
    # Finding ids are stable ("secrets", "no-tests", "ruff-S608"...); the title breaks ties for repeated ids.
    return f"{f.get('id', '')}|{f.get('title', '') if not f.get('id') else ''}"


def compare(old: dict, new: dict) -> dict:
    """old/new are saved reviews ({"id", "created", "score", "data"}). Returns a JSON-ready summary."""
    od, nd = old["data"], new["data"]
    before = {_key(f): f for f in od["findings"]}
    after = {_key(f): f for f in nd["findings"]}
    fixed = [before[k] for k in before if k not in after]
    added = [after[k] for k in after if k not in before]
    still = [after[k] for k in after if k in before]
    cats = {}
    for name, c in nd["categories"].items():
        was = od["categories"].get(name, {}).get("score")
        cats[name] = {"from": was, "to": c["score"], "max": c["max"],
                      "delta": round(c["score"] - was, 1) if was is not None else None}

    def brief(f: dict) -> dict:
        return {"id": f.get("id", ""), "title": f["title"], "severity": f["severity"], "category": f["category"]}

    return {"repo": nd["repo"], "from_id": old["id"], "to_id": new["id"], "from_created": old["created"],
            "to_created": new["created"], "from_score": old["score"], "to_score": new["score"],
            "delta": new["score"] - old["score"], "categories": cats,
            "fixed": [brief(f) for f in fixed], "new": [brief(f) for f in added], "still": [brief(f) for f in still]}


def compare_markdown(c: dict) -> str:
    sign = "+" if c["delta"] >= 0 else ""
    out = [f"# {c['repo'].removeprefix('local/')}: {c['from_score']} → {c['to_score']} ({sign}{c['delta']})", "",
           "| Category | Before | After |", "|---|---|---|"]
    for k, v in c["categories"].items():
        was = "–" if v["from"] is None else f"{v['from']:g}"
        out.append(f"| {k} | {was} | {v['to']:g}/{v['max']} |")
    for title, key, mark in (("Fixed", "fixed", "✅"), ("New problems", "new", "🆕"), ("Still to fix", "still", "⬜")):
        if c[key]:
            out += ["", f"## {title} ({len(c[key])})", ""] + [f"- {mark} {f['title']} ({f['severity']})" for f in c[key]]
    return "\n".join(out) + "\n"
