"""Resume vs code: which claims on your resume your repos actually prove.

An interviewer will open your GitHub while reading your resume. This finds the gaps first:
skills you list that no repo uses, and numbers (tests, users, accuracy) you'll be asked to back up.
"""
from __future__ import annotations

import io
import re
from dataclasses import asdict, dataclass, field

from .digest import TECH


def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in reader.pages[:6])
    except Exception as e:  # noqa: BLE001 - any broken PDF becomes a clear message
        raise ValueError(f"Could not read this PDF ({type(e).__name__}). Paste the resume text instead.") from e


# How each skill is usually written on a resume (word-boundary, case-insensitive).
RESUME_NAMES: dict[str, str] = {
    "Python": r"python", "JavaScript": r"javascript|\bjs\b", "TypeScript": r"typescript", "Java": r"\bjava\b(?!\s*script)",
    "C++": r"c\+\+", "C": r"\bc\b(?![+#])", "Go": r"\bgolang\b|\bgo\b(?= ?\(|,)", "Rust": r"\brust\b", "Kotlin": r"kotlin",
    "Dart": r"\bdart\b", "SQL": r"\bsql\b", "HTML": r"\bhtml5?\b", "CSS": r"\bcss3?\b", "FastAPI": r"fast ?api", "Flask": r"\bflask\b",
    "Django": r"django", "Express": r"express(\.js)?", "Node.js": r"node(\.js|js)?\b", "React": r"react(\.js|js)?\b(?! native)",
    "Next.js": r"next\.?js", "Vue": r"\bvue", "Angular": r"angular", "Tailwind CSS": r"tailwind", "Streamlit": r"streamlit",
    "Flutter": r"flutter", "Spring Boot": r"spring", "PostgreSQL": r"postgres", "MySQL": r"mysql", "MongoDB": r"mongo",
    "SQLite": r"sqlite", "Redis": r"redis", "DuckDB": r"duckdb", "SQLAlchemy": r"sqlalchemy", "Firebase": r"firebase",
    "Supabase": r"supabase", "Pandas": r"pandas", "NumPy": r"numpy", "scikit-learn": r"scikit|sklearn",
    "TensorFlow": r"tensorflow", "PyTorch": r"pytorch|\btorch\b", "Keras": r"keras", "OpenCV": r"opencv",
    "Matplotlib": r"matplotlib", "Hugging Face": r"hugging ?face|transformers", "LangChain": r"langchain",
    "LlamaIndex": r"llama ?index", "OpenAI API": r"openai", "Gemini API": r"gemini", "Groq": r"\bgroq\b", "Ollama": r"ollama",
    "Whisper": r"whisper", "RAG": r"\brag\b|retrieval.augmented", "MCP": r"\bmcp\b|model context protocol",
    "Docker": r"docker", "Kubernetes": r"kubernetes|\bk8s\b", "GitHub Actions": r"github actions|ci/cd", "AWS": r"\baws\b|amazon web",
    "GCP": r"\bgcp\b|google cloud", "Azure": r"\bazure\b", "Vercel": r"vercel", "Render": r"\brender\b(?=[ ,.)]|$)",
    "Cloudflare Workers": r"cloudflare", "Celery": r"celery", "Kafka": r"kafka", "GraphQL": r"graphql", "REST APIs": r"\brest\b|restful",
    "WebSockets": r"websocket", "pytest": r"pytest", "Jest": r"\bjest\b", "Vitest": r"vitest", "Selenium": r"selenium",
    "Playwright": r"playwright", "BeautifulSoup": r"beautiful ?soup|bs4", "FFmpeg": r"ffmpeg", "Telegram Bot API": r"telegram",
    "Twilio": r"twilio", "Razorpay": r"razorpay", "Stripe": r"stripe", "JWT": r"\bjwt\b", "OAuth": r"oauth",
}
assert set(RESUME_NAMES) <= set(TECH), set(RESUME_NAMES) - set(TECH)  # noqa: S101 - keep the two lists in sync

NUMBER_CLAIM = re.compile(r"[^.;\n•]*?\b\d[\d,.]*\s*(?:\+|k\b|K\b|%|x\b|×)?\s*(?:automated\s+)?"
                          r"(?:tests?|users?|students?|downloads?|stars?|accuracy|requests?|queries|questions|rows|files|"
                          r"datasets?|states|customers?|clients?|reels?|views|followers|ms|seconds?|minutes?|hours?|%)[^.;\n•]*", re.I)
TEST_NUM = re.compile(r"(\d[\d,]*)\+?\s+(?:automated\s+|unit\s+|passing\s+|integration\s+)*tests?\b", re.I)


@dataclass
class ResumeCheck:
    proven: list[str] = field(default_factory=list)  # skills on the resume that a repo uses
    unproven: list[str] = field(default_factory=list)  # on the resume, in no repo
    hidden: list[str] = field(default_factory=list)  # used in repos, missing from the resume
    numbers: list[dict] = field(default_factory=list)  # {"claim", "status", "note"}

    def to_dict(self) -> dict:
        return asdict(self)


def check(resume: str, stacks: dict[str, list[str]], test_counts: dict[str, int]) -> ResumeCheck:
    """stacks: repo → detected skills. test_counts: repo → number of tests found."""
    text = resume or ""
    listed = [k for k, rx in RESUME_NAMES.items() if re.search(rx, text, re.I)]
    used: dict[str, list[str]] = {}
    for repo, skills in stacks.items():
        for sk in skills:
            used.setdefault(sk, []).append(repo.split("/")[-1])
    out = ResumeCheck()
    for sk in listed:
        (out.proven if sk in used else out.unproven).append(sk)
    noteworthy = {"Docker", "FastAPI", "React", "PostgreSQL", "RAG", "MCP", "GitHub Actions", "TypeScript", "pytest", "DuckDB",
                  "Redis", "AWS", "LangChain", "Firebase", "Streamlit", "Flask", "Django", "Next.js", "Telegram Bot API",
                  "SQLAlchemy", "Pandas", "scikit-learn", "PyTorch", "TensorFlow", "Whisper", "FFmpeg", "Gemini API", "OpenAI API"}
    out.hidden = sorted(sk for sk in used if sk in noteworthy and sk not in listed)
    total_tests = sum(test_counts.values())
    for m in NUMBER_CLAIM.finditer(text):
        claim = re.sub(r"\s+", " ", m.group(0)).strip(" ,;:-")[:160]
        if len(claim) < 6:
            continue
        nums = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", claim)]
        tm = TEST_NUM.search(claim)
        if tm:
            n = int(tm.group(1).replace(",", ""))
            short = {r.split("/")[-1]: c for r, c in test_counts.items()}
            close = [f"{r}: {c}" for r, c in short.items() if abs(c - n) <= max(2, n * 0.1)]
            if not close and abs(total_tests - n) <= max(2, n * 0.1) and len(short) > 1:
                close = [f"all repos together: {total_tests}"]
            listing = ", ".join(f"{r}: {c}" for r, c in short.items()) or "no"
            out.numbers.append({"claim": claim, "status": "proven" if close else "check",
                                "note": (f"Matches the tests in your code ({close[0]})." if close else
                                         f"Your reviewed repos have {listing} tests. Update the number or push the missing tests (note: a parametrized test counts once here, but pytest counts each case).")})
            if len(nums) > 1:
                out.numbers[-1]["note"] += " The other numbers here can't be proven from code: know how you measured them."
        else:
            out.numbers.append({"claim": claim, "status": "explain",
                                "note": "Code can't prove this. Be ready to say exactly how you measured it."})
    seen: set[str] = set()
    out.numbers = [n for n in out.numbers if not (n["claim"] in seen or seen.add(n["claim"]))][:12]  # type: ignore[func-returns-value]
    return out
