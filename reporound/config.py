"""Settings, read from environment variables or a .env file in the project folder."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .public import is_public

ROOT = Path(__file__).resolve().parent.parent
# Running from the project folder (git clone + pip install -e .) keeps data in ./data; an installed copy uses ~/.reporound.
HOME_DATA = ROOT / "data" if (ROOT / "pyproject.toml").exists() else Path.home() / ".reporound"


def load_dotenv(path: Path | None = None) -> None:
    """Tiny .env reader (KEY=value lines) for the project folder, then the current folder. Real env variables win."""
    for p in [path] if path else [ROOT / ".env", Path.cwd() / ".env"]:
        if p.exists():
            _read_env(p)


def _read_env(path: Path) -> None:
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")
        if key.strip() and value:
            os.environ.setdefault(key.strip(), value)


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in os.environ.get(name, default).split(",") if x.strip()]


@dataclass
class Provider:
    name: str
    base_url: str
    api_key: str
    models: list[str]


@dataclass
class Settings:
    providers: list[Provider] = field(default_factory=list)
    github_token: str = ""
    data_dir: Path = HOME_DATA
    max_repo_mb: int = 60
    max_files: int = 4000
    ai_timeout: float = 45.0

    @property
    def ai_enabled(self) -> bool:
        return bool(self.providers)


def settings() -> Settings:
    load_dotenv()
    providers = []
    if os.environ.get("GEMINI_API_KEY"):
        providers.append(Provider("gemini", os.environ.get("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"),
                                  os.environ["GEMINI_API_KEY"],
                                  _list("GEMINI_MODELS", "gemini-3.8-flash,gemini-3.6-flash,gemini-3.5-flash-lite")))
    if os.environ.get("GROQ_API_KEY"):
        providers.append(Provider("groq", os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1"),
                                  os.environ["GROQ_API_KEY"], _list("GROQ_MODELS", "openai/gpt-oss-120b,openai/gpt-oss-20b")))
    data_dir = Path(os.environ.get("REPOROUND_DATA", str(HOME_DATA)))
    return Settings(providers=providers, github_token=os.environ.get("GITHUB_TOKEN", ""), data_dir=data_dir,
                    max_repo_mb=int(os.environ.get("REPOROUND_MAX_REPO_MB", "30" if is_public() else "60")),
                    ai_timeout=float(os.environ.get("REPOROUND_AI_TIMEOUT", "45")))
