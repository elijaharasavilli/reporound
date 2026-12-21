# RepoRound 1.0: your steps (PowerShell)

Your laptop already has RepoRound at `C:\Projects\reporound` with its `.venv`, and it is on GitHub.
This update adds fix prompts, before/after comparison and a GitHub Action. About 20 minutes.

## 1. Copy the update in (3 min)

```powershell
cd C:\Projects\reporound
Expand-Archive "$HOME\Downloads\RepoRound-1.0.zip" -DestinationPath "$HOME\Desktop\reporound-1.0" -Force
Copy-Item "$HOME\Desktop\reporound-1.0\reporound\*" . -Recurse -Force
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest -q
```

The last line must say **46 passed** (no warning now).

## 2. Get your free keys (10 min, once)

You need the Gemini key for the AI parts. Groq and GitHub are optional but help.

**Gemini (free, needed for the AI review and AI interview questions)**
1. Open https://aistudio.google.com/apikey and sign in with Google.
2. Click **Create API key**. Copy it (starts with `AIza`).

**Groq (free, backup when Gemini is busy)**
1. Open https://console.groq.com/keys and sign in.
2. **Create API Key**, name it `reporound`, copy it right away (shown once, starts with `gsk_`).

**GitHub token (free, stops the "60 requests an hour" limit when reviewing your whole profile)**
1. GitHub → your photo → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**.
2. Name `reporound`, expiration 90 days, Repository access **Public repositories (read-only)**. No other permissions.
3. **Generate token**, copy it (starts with `github_pat_`).

Put them in `.env` (it is in `.gitignore`, so it never goes to GitHub):

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

```
GEMINI_API_KEY=AIza...
GROQ_API_KEY=gsk_...
GITHUB_TOKEN=github_pat_...
```

No spaces, no quotes. Save. Never send the keys to anyone or show them in a photo.

## 3. Run it and try the new parts (5 min)

```powershell
.venv\Scripts\reporound
```

The browser opens http://127.0.0.1:8090. Top right should say **AI on (gemini + groq)**.

1. Type `elijaharasavilli` and press **Review**.
2. Open a repo. On any problem press **Copy fix prompt** and paste it into Claude Code or Cursor.
3. Fix one thing, push, then press **Review again after fixing**. You should see **Since the last review: X → Y**
   with what you fixed.
4. Try **Interview me on this repo** (Full interview, 4 questions, one answer by mic in Chrome or Edge).

## 4. Push and tag (3 min)

Open a second PowerShell window (keep the app running in the first):

```powershell
cd C:\Projects\reporound
git add -A
git status                     # no .env, no .venv, no data\ in the list
git commit -m "RepoRound 1.0: fix prompts, before/after, GitHub Action"
git push
git tag v1.0.0
git tag v1
git push origin v1.0.0 v1
```

The `v1` tag is what other repos use in `uses: elijaharasavilli/reporound@v1`.

Open the repo's **Actions** tab: both jobs (**test** and **self-review**) must be green. Click the self-review run
to see the score and fix list in its summary.

## 5. Optional: put the Action in your other repos

In AutoReel, ChaosLLM, AID or CampusBot, add `.github/workflows/reporound.yml`:

```yaml
name: Repo Review
on: [push, pull_request]
permissions:
  contents: read
jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: elijaharasavilli/reporound@v1
        with:
          fail-under: "70"
```

Every push then shows that repo's score in its Actions summary.

## Resume line (after you used it on your real repos)

> Built RepoRound, an AI mock interviewer that reads a candidate's GitHub code: a static Repo Review (ruff, secret
> scanning, README and CI checks) scores repos out of 100 with fix prompts for coding agents, and a Gemini/Groq
> interviewer asks questions about the candidate's own files and follows up on vague answers. Ships as a web app,
> a CLI and a GitHub Action; 46 tests, CI on Linux and Windows, and it reviews its own code on every push.
