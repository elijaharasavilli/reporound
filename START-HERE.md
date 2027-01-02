# RepoRound: your steps (PowerShell)

Your laptop has RepoRound at `C:\Projects\reporound` with its `.venv`.

## 1. Start it

```powershell
cd C:\Projects\reporound
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\reporound
```

The browser opens http://127.0.0.1:8090. Press Ctrl+C in PowerShell to stop.

## 2. Free keys (once, all optional)

Put them in `.env` (copy `.env.example` first). `.env` never goes to GitHub. Never show the keys in a photo.

- **Gemini**, for the AI notes and interview questions: https://aistudio.google.com/apikey
- **Groq**, the backup: https://console.groq.com/keys
- **GITHUB_TOKEN**, more than 60 questions to GitHub in an hour: GitHub, Settings, Developer settings, Fine-grained tokens,
  Public repositories (read-only).

If the first page says that GitHub refused your token, make a new one and replace the old one in `.env`.

## 3. See a weekly report without Telegram

```powershell
.venv\Scripts\reporound weekly --preview YOUR-GITHUB-NAME --language Telugu --pdf week.pdf
start week.pdf
```

If Telugu looks strange in the black window, that is only the window. The PDF is right.

## 4. The weekly check on Telegram

1. In Telegram open **@BotFather**, send `/newbot`, choose a name and a username that ends with `bot`.
2. Put the long token into `.env`: `REPOROUND_TELEGRAM_TOKEN=...` Show it to nobody.
3. Start the bot:

```powershell
.venv\Scripts\reporound weekly
```

4. Open the printed link on your phone and press Start. Only the first person who opens it becomes the owner.
5. Send `/me YOUR-GITHUB-NAME`, choose a language, press **Check now**.
6. For a friend: `/add friends-github-name`, and send him the link you get.

The bot works only while this window is open. For every Monday, run it on a computer or server that stays on. If it was off on
Monday, the report comes when it is on again, until Wednesday.

## 5. In your other repos (GitHub Action)

See "Use it in your own CI" in the README.
