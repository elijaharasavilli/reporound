"""The measured test of the second check: the test itself must be fair and count right."""
import ast
import re
import types

from evals.cases import CASES, claims
from evals.review_eval import run
from reporound.verify import find_line


def test_every_claim_has_a_real_twin_and_its_quote_is_in_the_code():
    cs = claims()
    assert len(cs) == 24 and sum(c["truth"] == "real" for c in cs) == 12
    for title, _f, _w, bug, good, evidence in CASES:
        assert bug != good and find_line(bug, evidence) is not None and find_line(good, evidence) is not None, title
        if "def " in bug:
            ast.parse(bug)
            ast.parse(good)


class Checker:
    """A stand-in for the AI: answers with a rule, so the counting can be tested."""

    def __init__(self, rule):
        self.rule, self.seen = rule, []

    def chat_json(self, system, user, **_):
        self.seen.append(user)
        parts = re.split(r"(?=^CLAIM \d+:)", user, flags=re.M)[1:]
        return types.SimpleNamespace(data={"checks": [{"n": i + 1, "verdict": self.rule(p), "why": "x"} for i, p in enumerate(parts)]})


def test_counting():
    good = {c[4].splitlines()[-1].strip() for c in CASES}
    fixed = [c[4] for c in CASES]

    def knows(part):
        code = "\n".join(re.sub(r"^\d+: ", "", ln) for ln in part.split("CODE:\n")[1].rstrip("\n").splitlines())
        return "false" if any(code.strip() == g.strip() for g in fixed) else "real"
    ai = Checker(knows)
    r = run(ai)
    assert good and (r["real_kept"], r["false_removed"], r["wrong_before"], r["wrong_after"]) == (12, 12, 50, 0)
    assert not any(w in " ".join(ai.seen) for w in ("-real", "-false"))  # the answer is never in the question
    r = run(Checker(lambda _p: "real"))
    assert (r["real_kept"], r["false_removed"], r["wrong_after"]) == (12, 0, 50)
    r = run(types.SimpleNamespace(chat_json=lambda *a, **k: None))
    assert r["checked"] == 0 and r["wrong_after"] is None
