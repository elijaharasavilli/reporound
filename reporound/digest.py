"""What the interviewer knows about a repo: stack, endpoints, settings, and the most important code.

The digest is plain text, sized to fit a free model's context comfortably (~28k characters).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .review import Review, deps_text
from .scan import RepoScan

# Skill name → regex over dependency files + source code + file paths. Used for the stack and the resume check.
TECH: dict[str, str] = {
    "Python": r"\.py\b", "JavaScript": r"\.(m|c)?jsx?\b", "TypeScript": r"\.tsx?\b|typescript", "Java": r"\.java\b",
    "C++": r"\.(cpp|cc|hpp)\b", "C": r"\.c\b", "Go": r"\.go\b|go\.mod", "Rust": r"Cargo\.toml", "Kotlin": r"\.kt\b",
    "Dart": r"\.dart\b", "SQL": r"\.sql\b|\bSELECT\b.+\bFROM\b", "HTML": r"\.html\b", "CSS": r"\.(s?css)\b",
    "FastAPI": r"\bfastapi\b", "Flask": r"\bflask\b", "Django": r"\bdjango\b", "Express": r"[\"']express[\"']",
    "Node.js": r"package\.json", "React": r"[\"']react[\"']|from ['\"]react['\"]", "Next.js": r"[\"']next[\"']\s*:",
    "Vue": r"[\"']vue[\"']", "Angular": r"@angular/core", "Svelte": r"[\"']svelte[\"']", "Tailwind CSS": r"tailwindcss",
    "Vite": r"[\"']vite[\"']", "Streamlit": r"\bstreamlit\b", "Flutter": r"pubspec\.yaml|package:flutter",
    "Spring Boot": r"spring-boot", "PostgreSQL": r"psycopg|asyncpg|postgres(ql)?://|\bpg\b[\"']|neon", "MySQL": r"mysql",
    "MongoDB": r"pymongo|mongoose|mongodb", "SQLite": r"sqlite", "Redis": r"\bredis\b", "DuckDB": r"duckdb",
    "SQLAlchemy": r"sqlalchemy", "Prisma": r"prisma", "Firebase": r"firebase", "Supabase": r"supabase",
    "Pandas": r"\bpandas\b", "NumPy": r"\bnumpy\b", "scikit-learn": r"sklearn|scikit-learn", "TensorFlow": r"tensorflow",
    "PyTorch": r"\btorch\b", "Keras": r"\bkeras\b", "OpenCV": r"opencv|\bcv2\b", "Matplotlib": r"matplotlib",
    "Hugging Face": r"transformers|huggingface", "LangChain": r"langchain", "LlamaIndex": r"llama.?index",
    "OpenAI API": r"\bopenai\b", "Gemini API": r"generativelanguage|google-genai|google\.generativeai|gemini",
    "Groq": r"\bgroq\b", "Anthropic API": r"anthropic", "Ollama": r"ollama", "Whisper": r"whisper",
    "RAG": r"embedding|vector ?(store|db|search)|faiss|chromadb|pgvector|bm25|retriev", "MCP": r"\bmcp\b|modelcontextprotocol",
    "Docker": r"Dockerfile|docker-compose", "Kubernetes": r"kind:\s*Deployment|kubectl", "GitHub Actions": r"\.github/workflows/",
    "AWS": r"boto3|aws-sdk|@aws-sdk", "GCP": r"google-cloud", "Azure": r"\bazure\b", "Vercel": r"vercel", "Render": r"render\.yaml|onrender",
    "Cloudflare Workers": r"wrangler", "Celery": r"\bcelery\b", "Kafka": r"kafka", "GraphQL": r"graphql",
    "REST APIs": r"@app\.(get|post)|@router\.(get|post)|app\.(get|post)\(|requests\.(get|post)|httpx|fetch\(", "WebSockets": r"websocket",
    "pytest": r"\bpytest\b", "Jest": r"\bjest\b", "Vitest": r"vitest", "Selenium": r"selenium", "Playwright": r"playwright",
    "BeautifulSoup": r"bs4|beautifulsoup", "FFmpeg": r"ffmpeg", "Telegram Bot API": r"python-telegram-bot|telegraf|telebot|api\.telegram",
    "Twilio": r"twilio", "Razorpay": r"razorpay", "Stripe": r"\bstripe\b", "JWT": r"\bjwt\b|jsonwebtoken", "OAuth": r"oauth",
    "Git": r".", "Linux": r"\.sh\b|#!/bin/(ba)?sh",
}
TECH_RX = {k: re.compile(v, re.I) for k, v in TECH.items()}

ENTRY = re.compile(r"(^|/)(main|app|server|index|api|bot|cli|__main__|manage|wsgi|asgi|routes?|agent|pipeline|core|"
                   r"App|router|handlers?|service|views|models?)\.(py|tsx?|jsx?|java|go|dart|kt)$")


FILE_LANGS = {"Python", "JavaScript", "TypeScript", "Java", "C++", "C", "Go", "Rust", "Kotlin", "Dart", "HTML", "CSS"}


def detect_stack(s: RepoScan) -> list[str]:
    deps = deps_text(s)
    paths = "\n".join(s.all_paths)
    sample = "\n".join(s.text(f.path)[:6000] for f in sorted(s.source_files, key=lambda f: -f.lines)[:25])
    hay = deps + "\n" + paths + "\n" + sample
    found = []
    for name, rx in TECH_RX.items():
        if name in ("Git",):
            continue
        if name in ("SQL",) and not (rx.search(paths) or re.search(r"\bSELECT\b[^\n]{0,200}\bFROM\b", sample)):
            continue
        # Languages are judged by the files that exist, not by words in the code
        # (a rules file mentioning ".java" doesn't make a repo a Java project).
        if rx.search(paths + "\n" + deps if name in FILE_LANGS else hay):
            found.append(name)
    return found


def endpoints(s: RepoScan) -> list[str]:
    out = []
    rx = re.compile(r"@(?:app|router|api|bp|blueprint)\.(get|post|put|patch|delete|route)\(\s*['\"]([^'\"]+)|"
                    r"\b(?:app|router)\.(get|post|put|patch|delete)\(\s*['\"`]([^'\"`]+)")
    for f in s.source_files:
        for m in rx.finditer(s.text(f.path)):
            verb = (m.group(1) or m.group(3) or "").upper()
            out.append(f"{verb} {m.group(2) or m.group(4)}  ({f.path})")
    return out[:30]


@dataclass
class Digest:
    repo: str
    stack: list[str]
    text: str
    key_files: list[str] = field(default_factory=list)


def build(s: RepoScan, rv: Review, budget: int = 28000) -> Digest:
    stack = detect_stack(s)
    eps = endpoints(s)
    parts = [f"# Repo: {rv.repo}  ({rv.url})",
             f"Stack detected: {', '.join(stack) or 'unknown'}",
             f"Size: {rv.stats['lines_of_code']:,} lines of code, {rv.stats['code_files']} code files, "
             f"{rv.stats['tests']} tests, CI workflows: {rv.stats['ci_workflows']}",
             f"Settings read from env: {', '.join(rv.stats['env_vars'][:15]) or 'none'}"]
    if eps:
        parts.append("API endpoints:\n" + "\n".join("  " + e for e in eps))
    parts.append(f"Repo Review score: {rv.score}/100 ({rv.grade}). Problems found:\n" +
                 "\n".join(f"  - [{f.severity}] {f.title}" + (f" at {', '.join(f.where[:2])}" if f.where else "")
                           for f in rv.findings[:14]) or "  none")
    parts.append("Folder tree:\n" + s.tree(90))
    readme = next((p for p in s.all_paths if re.fullmatch(r"(?i)readme(\.md|\.rst|\.txt)?", p)), None)
    if readme:
        parts.append("README (start):\n" + s.text(readme)[:3500])
    head = "\n\n".join(parts)
    room = budget - len(head)
    # Most important code first: entry points, then the biggest source files.
    files = sorted(s.source_files, key=lambda f: (not ENTRY.search(f.path), -min(f.lines, 800)))
    chunks, used = [], []
    for f in files:
        if room < 1500:
            break
        text = s.text(f.path)
        take = min(len(text), 6000 if ENTRY.search(f.path) else 3500, room - 200)
        if take < 400:
            continue
        chunks.append(f"--- FILE {f.path} ({f.lines} lines){' [truncated]' if take < len(text) else ''}\n{text[:take]}")
        used.append(f.path)
        room -= take + 80
    return Digest(rv.repo, stack, head + "\n\nKEY CODE:\n" + "\n\n".join(chunks), used)
