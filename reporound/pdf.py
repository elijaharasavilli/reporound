"""A review or a weekly report as a PDF: paper, ink and a red pen, like the page. Also in Telugu, Hindi and Tamil.

Needs two small packages (pip install "reporound[pdf]"). Without them everything else still works.
"""
from __future__ import annotations

import re
from pathlib import Path

from .simple import CODES

FONTS = Path(__file__).parent / "fonts"
RED, INK, MUTED, RULE, PAPER, GREEN = (200, 50, 30), (27, 26, 23), (107, 101, 90), (217, 207, 188), (255, 253, 248), (47, 107, 79)
SCRIPT = {"en": "Latn", "te": "Telu", "hi": "Deva", "ta": "Taml"}
LEFT, WIDE = 24, 168  # millimetres


def available() -> bool:
    try:
        import fpdf  # noqa: F401
        import uharfbuzz  # noqa: F401
    except ImportError:
        return False
    return True


def clean(text: str) -> str:
    """Only signs our fonts have. An arrow becomes a word, a picture sign disappears."""
    text = str(text).replace("→", "to").replace("×", "x").replace("≥", ">=").replace("✓", "").replace("⚙", "gear")
    return re.sub(r"[^\u0020-\u007E\u00A0-\u00FF\u0900-\u097F\u0B80-\u0BFF\u0C00-\u0C7F\u200C\u200D\u2013\u2014\u2018-\u201D\u2022\u2026\u20B9]", "", text)


class Paper:
    """An A4 page with the red margin line. Small helpers around fpdf2."""

    def __init__(self, language: str, footer: str):
        from fpdf import FPDF

        class Sheet(FPDF):
            def header(self) -> None:
                self.set_fill_color(*PAPER)
                self.rect(0, 0, 210, 297, style="F")
                self.set_draw_color(231, 165, 151)
                self.set_line_width(.4)
                self.line(LEFT - 8, 0, LEFT - 8, 297)
                self.set_y(22)

            def footer(self) -> None:
                self.set_xy(LEFT, -14)
                self.set_font("text", size=8)
                self.set_text_color(*MUTED)
                self.cell(WIDE, 5, f"{footer}   {self.page_no()}")

        code = CODES.get(language, "en")
        name = "latin" if code == "en" else code
        self.p = p = Sheet(format="A4")
        p.add_font("text", "", FONTS / f"{name}-400.ttf")
        p.add_font("text", "B", FONTS / f"{name}-700.ttf")
        p.add_font("latin", "", FONTS / "latin-400.ttf")
        p.add_font("title", "", FONTS / "fraunces-700.ttf")
        p.add_font("hand", "", FONTS / "caveat-700.ttf")
        # Telugu, Hindi and Tamil letters join. The script is named here, because a line that starts with an English word would be
        # taken for English, and then the letters after it do not join.
        p.set_text_shaping(True, direction="ltr", script=SCRIPT[code])
        p.set_margins(LEFT, 22, 210 - LEFT - WIDE)
        p.set_auto_page_break(True, 20)
        p.add_page()

    def text(self, s: str, size: float = 10.5, bold: bool = False, color=INK, font: str = "text", gap: float = 1.5, width: float = WIDE, x: float = LEFT) -> None:
        self.p.set_font(font, "B" if bold else "", size)
        self.p.set_text_color(*color)
        self.p.set_x(x)
        self.p.multi_cell(width, size * .52, clean(s), align="L", new_x="LMARGIN", new_y="NEXT")
        self.p.ln(gap)

    def heading(self, s: str) -> None:
        if self.p.get_y() > 245:
            self.p.add_page()
        self.p.ln(4)
        self.text(s, 14, bold=True, gap=1)
        self.p.set_draw_color(*INK)
        self.p.set_line_width(.5)
        self.p.line(LEFT, self.p.get_y(), LEFT + WIDE, self.p.get_y())
        self.p.ln(3)

    def stamp(self, score: int, word: str, x: float = 170, y: float = 40, r: float = 19) -> None:
        p = self.p
        with p.rotation(10, x, y):
            p.set_draw_color(*RED)
            for radius, line in ((r, 1.3), (r - 2.6, .4)):
                p.set_line_width(line)
                p.circle(x, y, radius, style="D")
            p.set_text_color(*RED)
            p.set_font("title", size=34)
            p.set_xy(x - r, y - 8)
            p.cell(2 * r, 13, str(score), align="C")
            p.set_font("latin", size=7)
            p.set_xy(x - r, y + 6)
            p.cell(2 * r, 4, word, align="C")

    def step(self, n: int, title: str, body: str, note: str) -> None:
        """One repair: a number in red pen, the title, the simple words, and the time."""
        p = self.p
        if p.get_y() > 250:
            p.add_page()
        top = p.get_y()
        p.set_font("hand", size=20)
        p.set_text_color(*RED)
        p.set_xy(LEFT, top - 1)
        p.cell(9, 8, f"{n}.")
        p.set_y(top)
        self.text(title, 11, bold=True, gap=.5, x=LEFT + 10, width=WIDE - 10)
        if body:
            self.text(body, 10, color=(58, 55, 47), gap=.5, x=LEFT + 10, width=WIDE - 10)
        self.text(note, 9, color=MUTED, gap=3.5, x=LEFT + 10, width=WIDE - 10)

    def graph(self, points: list[int], height: float = 34) -> None:
        """The last weeks as one red line, from 0 to 100."""
        p, top, step = self.p, self.p.get_y() + 6, (WIDE - 20) / max(len(points) - 1, 1)
        x, y = (lambda i: LEFT + 8 + i * step), (lambda v: top + height - v / 100 * height)
        p.set_line_width(.2)
        p.set_draw_color(*RULE)
        for v in (0, 50, 100):
            p.line(LEFT, y(v), LEFT + WIDE, y(v))
        p.set_draw_color(*RED)
        p.set_line_width(1)
        for i in range(len(points) - 1):
            p.line(x(i), y(points[i]), x(i + 1), y(points[i + 1]))
        p.set_font("hand", size=15)
        p.set_text_color(*RED)
        p.set_fill_color(*RED)
        for i, v in enumerate(points):
            p.circle(x(i), y(v), 1.5, style="F")
            p.set_xy(x(i) - 8, y(v) - 8)
            p.cell(16, 6, str(v), align="C")
        p.set_y(top + height + 5)

    def bytes(self) -> bytes:
        return bytes(self.p.output())


LABELS = {
    "English": dict(plan="Fix plan", ok="What is already good", simple="What to do, in simple words", min="about {m} minutes, +{p} points", clean="Nothing to fix.",
                    guess="Minutes are a guess for doing it by hand.", repos="Your repos", graph="Your weeks", top="Fix these this week", week="Weekly report"),
    "Telugu": dict(plan="ఏది ముందు సరిచేయాలి", ok="ఇప్పటికే బాగున్నవి", simple="ఏం చేయాలి, సులభమైన మాటల్లో", min="సుమారు {m} నిమిషాలు, +{p} points", clean="సరిచేయాల్సింది ఏమీ లేదు.",
                   guess="నిమిషాలు ఒక అంచనా మాత్రమే.", repos="మీ repos", graph="మీ వారాలు", top="ఈ వారం ఇవి సరిచేయండి", week="వారం report"),
    "Hindi": dict(plan="पहले क्या ठीक करें", ok="जो पहले से अच्छा है", simple="क्या करना है, आसान शब्दों में", min="लगभग {m} मिनट, +{p} points", clean="ठीक करने को कुछ नहीं है.",
                  guess="मिनट सिर्फ़ एक अंदाज़ा हैं.", repos="आपके repos", graph="आपके हफ़्ते", top="इस हफ़्ते ये ठीक करें", week="हफ़्ते की report"),
    "Tamil": dict(plan="முதலில் எதை சரி செய்வது", ok="ஏற்கனவே நன்றாக உள்ளவை", simple="என்ன செய்வது, எளிய சொற்களில்", min="சுமார் {m} நிமிடங்கள், +{p} points", clean="சரி செய்ய எதுவும் இல்லை.",
                  guess="நிமிடங்கள் ஒரு மதிப்பீடு மட்டுமே.", repos="உங்கள் repos", graph="உங்கள் வாரங்கள்", top="இந்த வாரம் இவற்றை சரி செய்யுங்கள்", week="வார report"),
}


def labels(language: str) -> dict:
    return LABELS.get(language, LABELS["English"])


def review_pdf(review: dict, plan: dict, language: str = "English") -> bytes:
    """One review on paper: score, categories, and the whole fix list in the best order."""
    d, w = review["data"], labels(language)
    p = Paper(language, f"RepoRound {d.get('version', '')}  github.com/elijaharasavilli/reporound".replace("  ", " "))
    p.text("RepoRound", 9, color=RED, font="latin", gap=1)
    p.text(d["repo"].split("/")[-1], 28, font="title", gap=1, width=118)
    p.text(d["repo"].removeprefix("local/"), 9, color=MUTED, font="latin", gap=12, width=118)
    p.stamp(d["score"], f"GRADE {d['grade']}")
    p.p.set_y(max(p.p.get_y(), 64))
    for name, c in d["categories"].items():
        p.text(f"{name}:  {'n/a' if c.get('skipped') else format(c['score'], 'g') + ' / ' + str(c['max'])}", 10, font="latin", gap=.3)
    p.heading(w["plan"])
    if plan["alert"]:
        p.text(plan["alert"], 10.5, color=RED, gap=4)
    for i, s in enumerate(plan["steps"], 1):
        p.step(i, s["title"], s["simple"] or s["fix"], w["min"].format(m=s["minutes"], p=s["points"]))
    p.text(w["guess"] if plan["steps"] else w["clean"], 9, color=MUTED)
    if d["strengths"]:
        p.heading(w["ok"])
        for s in d["strengths"]:
            p.text(s, 10, color=GREEN, font="latin", gap=.5)
    return p.bytes()


def weekly_pdf(report: dict, language: str = "English") -> bytes:
    """The Monday report of one person, see weekly.py for what is in it."""
    w = labels(language)
    p = Paper(language, "RepoRound  github.com/elijaharasavilli/reporound")
    p.text(f"{w['week']}, {report['date']}", 9.5, color=RED, gap=1)
    p.text(report["user"], 28, font="title", gap=1, width=118)
    p.text(report["headline"], 11, gap=10, width=118)
    p.stamp(report["average"], "AVERAGE")
    p.p.set_y(max(p.p.get_y(), 64))
    if len(report["weeks"]) > 1:
        p.heading(w["graph"])
        p.graph(report["weeks"])
    p.heading(w["top"])
    if report["alert"]:
        p.text(report["alert"], 10.5, color=RED, gap=4)
    for i, s in enumerate(report["top"], 1):
        p.step(i, f"{s['repo']}: {s['title']}", s["simple"], w["min"].format(m=s["minutes"], p=s["points"]))
    p.text(w["guess"] if report["top"] else w["clean"], 9, color=MUTED)
    p.heading(w["repos"])
    for i, r in enumerate(report["repos"]):  # two next to each other, so most reports stay on one page
        move = "" if not r["delta"] else f"   ({'+' if r['delta'] > 0 else ''}{r['delta']})"
        y = p.p.get_y()
        p.text(f"{r['score']}   {r['name']}{move}"[:44], 10.5, color=GREEN if r["delta"] > 0 else RED if r["delta"] < 0 else INK, font="latin", gap=.8,
               width=WIDE / 2, x=LEFT + (i % 2) * WIDE / 2)
        if i % 2 == 0 and i + 1 < len(report["repos"]) and p.p.get_y() > y:
            p.p.set_y(y)
    return p.bytes()
