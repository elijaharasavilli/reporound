"""Every problem in simple words: English, Telugu, Hindi and Tamil. Written by hand in words.json, so it needs no AI key.

Technical words stay in English, the way students say them in class.
"""
from __future__ import annotations

import json
from pathlib import Path

CODES = {"English": "en", "Telugu": "te", "Hindi": "hi", "Tamil": "ta"}
NATIVE = {"English": "English", "Telugu": "తెలుగు", "Hindi": "हिन्दी", "Tamil": "தமிழ்"}
LEAK = {  # a leaked key can't wait for a free hour, so this stands above every plan
    "English": "Before anything else: cancel the leaked key on the website where you got it. It takes about 2 minutes. Deleting it from the code is not enough, old versions on GitHub still show it.",
    "Telugu": "అన్నిటికంటే ముందు: key తీసుకున్న website లో ఆ key ని cancel చేయండి. సుమారు 2 నిమిషాలు పడుతుంది. Code నుంచి తీసేస్తే సరిపోదు, GitHub లో పాత versions లో అది ఇంకా కనిపిస్తుంది.",
    "Hindi": "सबसे पहले: जिस website से key ली थी, वहाँ उसे cancel करें. इसमें लगभग 2 मिनट लगते हैं. Code से हटाना काफ़ी नहीं है, GitHub के पुराने versions में वह अब भी दिखती है.",
    "Tamil": "எல்லாவற்றுக்கும் முன்: key வாங்கிய website இல் அந்த key ஐ cancel செய்யுங்கள். சுமார் 2 நிமிடங்கள் ஆகும். Code இலிருந்து நீக்கினால் போதாது, GitHub இல் பழைய versions இல் அது இன்னும் தெரியும்.",
}
WORDS: dict[str, dict[str, str]] = json.loads(Path(__file__).with_name("words.json").read_text(encoding="utf-8"))

SAME = {  # several rules that mean the same thing for a student
    "ruff-S102": "run-text", "ruff-S307": "run-text", "js-eval": "run-text", "ruff-S602": "shell", "ruff-S605": "shell",
    "ruff-S608": "sql", "ruff-S301": "pickle", "ruff-S105": "password", "ruff-S106": "password", "ruff-S107": "password",
    "ruff-S501": "https", "ruff-S113": "timeout", "ruff-S104": "open-door", "ruff-S324": "weak-hash", "ruff-S311": "random",
    "js-innerhtml": "xss", "ruff-C901": "long-funcs", "ruff-F821": "undefined", "ruff-F811": "twice", "ruff-F841": "unused",
    "ruff-F401": "unused", "ruff-B007": "unused", "ruff-B006": "mutable", "ruff-B904": "raise-from", "js-console": "console",
    "junk-dirs": "junk", "junk-files": "junk",
}


def group(finding_id: str) -> str:
    """The name of this problem in words.json."""
    if finding_id in SAME:
        return SAME[finding_id]
    if finding_id.startswith("ruff-E"):
        return "syntax"
    if finding_id.startswith("ruff-"):
        return "security" if finding_id.startswith("ruff-S") else "bug-pattern"
    return finding_id


def explain(finding_id: str, language: str = "English") -> str:
    """One problem in simple words. Empty when nobody wrote it down yet; the page then shows only the normal text."""
    words = WORDS.get(group(finding_id), {})
    return words.get(CODES.get(language, "en"), words.get("en", ""))


def explain_all(findings: list[dict], language: str) -> list[str]:
    return [explain(f["id"], language) for f in findings]
