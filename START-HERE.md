# RepoRound: your steps (about 30 minutes)

Everything is built and tested here: 34 tests pass, ruff is clean, and RepoRound reviews its own code at 93-96/100.
What I could NOT do from my side: call real Gemini/Groq, use the GitHub API (my workspace blocks it), and test voice
in a real browser. Those are your first live checks.

## 1. Put it on your laptop (5 min)

Extract the zip to `C:\Projects\reporound`. Then in **Command Prompt** (not PowerShell):

```
cd C:\Projects\reporound
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
pytest -q
```

You should see **34 passed**. 📸 Screenshot.

## 2. Add your free AI keys (2 min)

```
copy .env.example .env
notepad .env
```

Paste your **Gemini** key after `GEMINI_API_KEY=` and your **Groq** key after `GROQ_API_KEY=`. Save.
(These are the same keys you made for CampusBot.) 🔒 Never send the keys to me or commit .env; it's already in .gitignore.

## 3. Run it (1 min)

```
reporound
```

Your browser opens **http://127.0.0.1:8090**. The pill at the top right should say **AI on (gemini + groq)**.

## 4. Try it on yourself (15 min)

1. Type `elijaharasavilli` and press **Review**. It reviews all your public repos (the first 5 get the AI review).
   📸 Screenshot the portfolio page.
2. Open **chaosllm**, read the fix list and the AI reviewer's drawbacks.
3. Click **Interview me on this repo**, pick **Full interview**, length **4 questions**.
4. Answer one question **with the mic** (use Chrome or Edge, allow the microphone), and one by typing.
5. Finish and look at the report. 📸 Screenshot the report.

Tell me:
- Were the AI questions about your real files? (If they feel generic, I'll tune the prompt.)
- Was any score clearly unfair?

## 5. Push to GitHub (5 min)

Create an empty **public** repo named `reporound` on GitHub (no README, no licence: they're already here). Then:

```
git init
git add -A
git commit -m "RepoRound: mock interviews about your own code + Repo Review"
git branch -M main
git remote add origin https://github.com/elijaharasavilli/reporound.git
git push -u origin main
```

Check **Actions**: CI runs on Linux and Windows and must go green. Then in the repo's **About** (⚙ icon) add:
- Description: `Get interviewed on the code you actually wrote. Repo Review + AI mock interviews about your own GitHub repos.`
- Topics: `interview-preparation, code-review, llm, fastapi, static-analysis, career, gemini, python`

## Handy commands

```
reporound review C:\Projects\campusbot       review a folder BEFORE you push it
reporound review elijaharasavilli/AutoReel-AI
reporound profile elijaharasavilli
reporound review . --md > FIXES.md           fix list as a Markdown checklist
```

## If something goes wrong

- **"GitHub's free limit (60 requests an hour) is used up"**: add a `GITHUB_TOKEN` in .env (steps are in .env.example).
- **The pill says "AI off"**: the key line in .env is empty or has spaces. Restart `reporound` after editing .env.
- **Mic does nothing**: use Chrome or Edge, and click the 🔒 in the address bar → allow Microphone.
- **AI says busy**: free tiers have per-minute limits. RepoRound switches to Groq automatically; wait a minute if both are busy.

## Later (optional)

- **Put it online for your friends**: Render → New → Blueprint → this repo (render.yaml is included). Add the Gemini key
  in Render's environment. Then put that link in About, and your own review will gain the "live demo" points.
- Resume bullet, after you've used it on real repos:
  > Built RepoRound, an AI mock interviewer that reads a candidate's GitHub code: a static Repo Review (ruff, secret
  > scanning, README and CI checks) scores repos out of 100, and a Gemini/Groq interviewer asks questions about the
  > candidate's own files, follows up on vague answers and checks resume claims against the code. FastAPI, 34 tests,
  > CI on Linux and Windows; the tool reviews its own code on every push.
