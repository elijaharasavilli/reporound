"""Make the finished review that every visitor of the online version can open at once (reporound/example.json).

    python scripts/make_example.py

It is a normal review of a small invented project, "weather-bot", written below with a few typical mistakes.
Nothing in the review is edited afterwards.
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from reporound.config import Settings  # noqa: E402
from reporound.github import RepoInfo  # noqa: E402
from reporound.service import App  # noqa: E402
from reporound.store import Store  # noqa: E402

BOT = '''"""A Telegram bot that answers with the weather of a city."""
import json
import os
import sqlite3

import requests

TOKEN = os.environ.get("BOT_TOKEN", "")
URL = "https://api.weather.example/v1/today?city="


def save(user, city):
    con = sqlite3.connect("weather.db")
    con.execute(f"INSERT INTO visits VALUES ('{user}', '{city}')")
    con.commit()


def weather(city):
    r = requests.get(URL + city)
    return r.json()


def answer(update):
    text = update["message"]["text"]
    user = update["message"]["from"]["id"]
    if text == "/start":
        return "Send me a city."
    elif text == "/help":
        return "Send me a city, for example Chennai."
    elif text.startswith("/today"):
        city = text.split()[1]
        data = weather(city)
        if "temp" not in data:
            return "I don't know this city."
        elif data["temp"] > 35:
            advice = "Very hot. Drink water."
        elif data["temp"] > 28:
            advice = "Warm. A cotton shirt is enough."
        elif data["temp"] > 18:
            advice = "Nice weather."
        elif data["temp"] > 8:
            advice = "Take a jacket."
        else:
            advice = "Very cold. Stay warm."
        save(user, city)
        return f"{city}: {data['temp']} degrees. {advice}"
    elif text.startswith("/week"):
        return json.dumps(weather(text.split()[1] + "&days=7"))
    try:
        return answer({"message": {"text": "/today " + text, "from": {"id": user}}})
    except:
        return "Something went wrong."
'''
FILES = {
    "bot.py": BOT,
    "requirements.txt": "requests>=2.32\n",
    ".gitignore": ".env\n__pycache__/\n*.db\n",
    "README.md": "# weather-bot\n\nA Telegram bot that tells you the weather of your city.\n\n## Install\n\n```\n"
                 "pip install -r requirements.txt\npython bot.py\n```\n",
    "tests/test_bot.py": "from bot import answer\n\n\ndef test_start():\n"
                         "    assert \"city\" in answer({\"message\": {\"text\": \"/start\", \"from\": {\"id\": 1}}})\n",
}


def write_project(folder: Path) -> Path:
    for name, text in FILES.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return folder


def make() -> dict:
    info = RepoInfo(owner="sample", name="weather-bot", description="A Telegram bot that tells you the weather of your city.")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        app = App(Settings(data_dir=Path(tmp)), store=Store(Path(tmp) / "x.db"))
        row = app.store.review(app._finish_review(write_project(Path(tmp) / "weather-bot"), info, False, "English")["id"])
        app.store.db.close()
    return row | {"id": "example"}


if __name__ == "__main__":
    example = make()
    text = json.dumps(example, ensure_ascii=False, indent=1) + "\n"
    (ROOT / "reporound" / "example.json").write_text(text, encoding="utf-8", newline="\n")
    print(example["repo"], example["score"])
