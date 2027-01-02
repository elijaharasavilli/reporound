"""Patterns in the code itself: long functions, JavaScript pitfalls, copy-paste, and how many tests there are."""
from __future__ import annotations

import ast
import hashlib
import re

from .rules import JS_RULES
from .scan import RepoScan


def python_shapes(s: RepoScan) -> dict:
    """Long functions, functions with many parameters, bare excepts (from the syntax tree)."""
    long_funcs, many_args, bare = [], [], []
    for f in s.source_files:
        if f.lang != "Python":
            continue
        try:
            tree = ast.parse(s.text(f.path))
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                n = (node.end_lineno or node.lineno) - node.lineno + 1
                # Don't count functions defined inside (route handlers in an app factory are judged on their own).
                n -= sum((d.end_lineno or d.lineno) - d.lineno + 1 for d in node.body
                         if isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)))
                if n > 60:
                    long_funcs.append((f"{f.path}:{node.lineno}", node.name, n))
                nargs = len([a for a in node.args.args + node.args.kwonlyargs if a.arg not in ("self", "cls")])
                if nargs > 8:
                    many_args.append((f"{f.path}:{node.lineno}", node.name, nargs))
            elif isinstance(node, ast.ExceptHandler) and node.type is None:
                bare.append(f"{f.path}:{node.lineno}")
    long_funcs.sort(key=lambda x: -x[2])
    return {"long_funcs": long_funcs, "many_args": many_args, "bare_except": bare}


# ------------------------------------------------------------------ other languages


# "reporound: ok, <reason>" in a comment on the line, or on the line above: the author looked at it and says why it is fine.
# It is counted and shown in the review, so nobody can hide a problem in silence. A reason needs a few real words.
ACCEPTED = re.compile(r"(?://|/\*|#)\s*reporound: ok,\s*(\S+(?:\s+\S+){2,})")


def accepted(s: RepoScan) -> list[str]:
    """Places where the author wrote why a warning does not apply."""
    return [f"{f.path}:{i}" for f in s.source_files for i, line in enumerate(s.text(f.path).splitlines(), 1)
            if f.lang in ("JavaScript", "TypeScript", "Vue", "Svelte") and ACCEPTED.search(line)]


def js_checks(s: RepoScan) -> dict[str, list[str]]:
    hits: dict[str, list[str]] = {r[0]: [] for r in JS_RULES}
    for f in s.source_files:
        if f.lang not in ("JavaScript", "TypeScript", "Vue", "Svelte") or re.search(r"\.min\.js$|(^|/)(public|static)/", f.path):
            continue
        before = ""
        for i, line in enumerate(s.text(f.path).splitlines(), 1):
            above, before = before, line
            if line.lstrip().startswith(("//", "*")) or ACCEPTED.search(line) or ACCEPTED.search(above):
                continue
            for rid, _c, _s, _cost, _t, rx, only_ts in JS_RULES:
                if only_ts and f.lang != "TypeScript":
                    continue
                if re.search(rx, line):
                    hits[rid].append(f"{f.path}:{i}")
    return hits


def _comparable_lines(text: str) -> list[tuple[int, str]]:
    """(line number, line) for the lines worth comparing: no comments, braces or imports.

    A long import list written one name per line ("from .x import (" ... ")", or "import {" ... "} from") is
    skipped too: two files that import the same names are not copy-paste code."""
    out: list[tuple[int, str]] = []
    closing = ""
    for i, raw in enumerate(text.splitlines(), 1):
        ln = raw.strip()
        if closing:
            if closing in ln:
                closing = ""
            continue
        if ln.startswith(("import ", "from ")) and ln.endswith(("(", "{")):
            closing = ")" if ln.endswith("(") else "}"
            continue
        if len(ln) > 3 and not ln.startswith(("#", "//", "import ", "from ", "*", "}", ")")):
            out.append((i, ln))
    return out


def duplicates(s: RepoScan, window: int = 8) -> list[tuple[str, str]]:
    """Blocks of 8+ identical lines appearing in two places (copy-paste code)."""
    seen: dict[str, str] = {}
    dups: list[tuple[str, str]] = []
    reported: set[tuple[str, str]] = set()
    for f in sorted(s.source_files, key=lambda f: f.path.startswith("docs/")):  # the published page last
        if f.path.startswith("docs/") and any(g.path.endswith("/" + f.path.rsplit("/", 1)[-1]) and not g.path.startswith("docs/")
                                              for g in s.source_files):
            continue  # GitHub Pages can only serve a copy, so a file with the same name in docs/ is not copy and paste
        lines = _comparable_lines(s.text(f.path))
        for k in range(len(lines) - window + 1):
            chunk = "\n".join(ln for _, ln in lines[k:k + window])
            h = hashlib.sha1(chunk.encode(), usedforsecurity=False).hexdigest()
            here = f"{f.path}:{lines[k][0]}"
            if h in seen:
                pair = (seen[h].split(":")[0], f.path)
                if pair not in reported:
                    reported.add(pair)
                    dups.append((seen[h], here))
            else:
                seen[h] = here
    return dups


def count_tests(s: RepoScan) -> int:
    n = 0
    for f in s.test_files:
        t = s.text(f.path)
        n += len(re.findall(r"^\s*(?:async\s+)?def\s+test_\w*", t, re.M))
        n += len(re.findall(r"\b(?:it|test)\s*\(\s*['\"`]", t))
        n += len(re.findall(r"@Test\b", t))
        n += len(re.findall(r"^func\s+Test\w+\(", t, re.M))
    return n
