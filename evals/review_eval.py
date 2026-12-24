"""Is the second look at the AI's claims any good? Measure it.

    python evals/review_eval.py          (uses your Gemini or Groq key from .env, about 6 calls)
    python evals/review_eval.py --runs 3 (three times, because an AI does not answer the same way each time)

Every bug appears twice: once for real, and once in code that is already correct. The claim is the same, so the checker can only
be right by reading the code. Without the second look a reader would see all 24 claims, and half of them would be wrong.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.cases import claims  # noqa: E402
from reporound.verify import verify_drawbacks  # noqa: E402

BATCH = 4  # a review has 4 to 7 claims, so they are asked in small groups here too


def run(ai, seed: int = 7) -> dict:
    todo = claims()
    rng = random.Random(seed)
    rng.shuffle(todo)
    names = {c["id"]: f"{rng.randrange(16**5):05x}" for c in todo}  # says nothing about the right answer
    rows = []
    for i in range(0, len(todo), BATCH):
        group = todo[i:i + BATCH]
        # each claim has its own path, so a bug and its corrected twin are never mixed up
        draw = [{**c["drawback"], "file": f"{names[c['id']]}/{c['drawback']['file']}"} for c in group]
        code = {d["file"]: c["code"] for d, c in zip(draw, group, strict=True)}
        out = verify_drawbacks(ai, draw, lambda p, code=code: code.get(p, ""))
        dropped = {d["file"] for d in out["dropped"]}
        for d, c in zip(draw, group, strict=True):
            said = "false" if d["file"] in dropped else d.get("check", "unsure")
            rows.append({"id": c["id"], "title": c["drawback"]["title"], "truth": c["truth"], "said": said, "checked": out["checked"]})
    return score(rows)


def score(rows: list[dict]) -> dict:
    ok = [r for r in rows if r["checked"]]
    real, wrong = [r for r in ok if r["truth"] == "real"], [r for r in ok if r["truth"] == "false"]
    shown = [r for r in ok if r["said"] != "false"]
    return {"claims": len(rows), "checked": len(ok), "real_kept": sum(r["said"] != "false" for r in real), "real": len(real),
            "false_removed": sum(r["said"] == "false" for r in wrong), "false": len(wrong),
            "wrong_before": round(100 * len(wrong) / len(ok)) if ok else None,
            "wrong_after": round(100 * sum(r["truth"] == "false" for r in shown) / len(shown)) if shown else None, "rows": rows}


def main() -> int:
    from reporound.config import settings
    from reporound.llm import AI

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--out", default=str(Path(__file__).with_name("results.json")))
    a = p.parse_args()
    ai = AI(settings())
    if not ai.enabled:
        print("No AI key found. Put GEMINI_API_KEY or GROQ_API_KEY in .env first (see the README).")
        return 1
    runs = []
    for n in range(a.runs):
        r = run(ai, seed=7 + n)
        runs.append(r)
        print(f"Run {n + 1}: checked {r['checked']} of {r['claims']}. Real bugs kept {r['real_kept']}/{r['real']}, "
              f"false alarms removed {r['false_removed']}/{r['false']}. Wrong claims shown: {r['wrong_before']}% before, {r['wrong_after']}% after.")
        for x in r["rows"]:
            if x["checked"] and x["said"] != x["truth"]:
                print(f"   {x['id']}: said {x['said']}  ({x['title']})")
    if not any(r["checked"] for r in runs):
        print("The AI did not answer, so there is no result. Nothing was saved.")
        return 1
    models = [f"{x.name}:{x.models[0]}" for x in ai.cfg.providers]
    Path(a.out).write_text(json.dumps({"when": time.strftime("%Y-%m-%d"), "first_choice_models": models, "runs": runs}, indent=1), encoding="utf-8")
    print(f"Saved in {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
