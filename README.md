<div align="center">

# RepoRound

**Get interviewed on the code you actually wrote.**

RepoRound reads your GitHub repos like a senior engineer, gives each one a score with a fix list in order of importance,
then runs a mock interview about *your own* files: by voice or text, with follow-up questions, scores and model answers.

[![CI](https://github.com/elijaharasavilli/reporound/actions/workflows/ci.yml/badge.svg)](https://github.com/elijaharasavilli/reporound/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-183b6e?logo=python&logoColor=ffe066)
![Tests](https://img.shields.io/badge/tests-131%20passing-ffe066?labelColor=183b6e)
![Reviews itself](https://img.shields.io/badge/reviews%20itself-85%2B%2F100-8be3b0?labelColor=183b6e)

<img src="docs/review.jpg" alt="A review on marked paper: the score stamp, red pen circles on weak categories, and numbered fixes with the points each one is worth" width="100%" />

</div>

**[Try it live](https://reporound-qmea.onrender.com)** (the first visit can take up to a minute to wake up)

https://github.com/user-attachments/assets/7bc5c104-d3b5-4103-8f01-89a9898f2d17

## Why

Most mock-interview apps ask textbook questions. Real interviewers open your GitHub and ask
*"why is this function 173 lines?"* or *"what happens when Gemini is down?"*. Most students can't answer
questions about their own code, and nobody tells them what a recruiter sees in the first 30 seconds.

RepoRound does both, before the real interview does.

## What it does

| | |
|---|---|
| **Repo Review** | Scores a repo out of 100 in 6 categories (Security, Testing & CI, Code quality, Documentation, Project hygiene, Recruiter appeal) and lists every problem with a concrete fix, sorted by impact. Links go straight to the line on GitHub. |
| **AI code review** | An AI senior engineer reads the key files and finds what static checks can't: design problems, missing validation, weak error handling. Then a second AI check reads the real code behind every claim: false ones are removed, and the rest are marked checked or not proven. |
| **Whole-profile review** | Type your username: every public repo is reviewed, with a portfolio score, which 4 repos to pin, which to archive, and a warning if any repo leaks API keys. |
| **Mock interview** | 6 round types: full interview, project deep-dive, code review grilling (your weak spots become questions), scale it 10x, client round (FDE), and resume vs code. Answer by voice (Chrome/Edge) or text. |
| **Like a real interviewer** | Vague answers get a follow-up question. Every answer gets a score, what was good, what was missing, and how a strong candidate would answer *about this code*. Feedback in English, Telugu, Hindi, Tamil and more. |
| **Resume vs code** | Upload your resume: skills no repo uses and numbers the code doesn't prove ("94 tests") are found and turned into interview questions. |
| **Fix plan by time** | 15 minutes, 1 hour or 3 hours? See what to fix first and the score you would reach. A leaked key always comes before everything. |
| **Simple words** | Every problem explained in two easy sentences in English, తెలుగు, हिन्दी and தமிழ், also read aloud. Written by hand, so it needs no AI key. |
| **With a friend** | Two GitHub names side by side: what you can take over from your friend, what you can show in return, and where to start. |
| **Before and after card** | A picture of your way from the first review to now, for LinkedIn or Instagram. It never mentions a leaked key. |
| **PDF** | Any review on paper, in the same four languages. |
| **Weekly check** | A private Telegram bot looks at your repos every Monday: one thing to do, what you repaired, and a PDF with your last weeks. |
| **Fix prompts** | Every problem comes with a ready-to-paste prompt for your coding agent (Claude Code, Cursor, Copilot, Codex): what is wrong, the exact file and line, how to fix it, what not to touch, and how to prove the fix worked. Copy one, or all of them as `FIX-PROMPTS.md`. |
| **Before / after** | Review again after fixing: RepoRound shows the score change, what you fixed, what is new, and how each category moved. Interview scores are charted over time. |
| **GitHub Action** | Put the Repo Review in any repo's CI with one step. The score and fix list land in the job summary, and the build can fail below a score you choose. |
| **Works without AI** | No key? You still get the full static review, questions built from your findings, and a self-scoring checklist. |

<table><tr>
<td width="50%"><img src="docs/interview.jpg" alt="Interview answer scored 5/10 with what was good, what was missing, and a sticky note of tips"/></td>
<td width="50%"><img src="docs/report.jpg" alt="Interview report: overall score, verdict, four skill scores and a study plan"/></td>
</tr></table>

## How it works

```mermaid
flowchart LR
  A[GitHub repo or local folder] -->|git clone --depth 1, never run| B[Scanner]
  B --> C[Static checks<br/>ruff · secrets · README · CI · hygiene]
  C --> D[Score + fix list]
  B --> E[Digest: stack, endpoints,<br/>key files, findings]
  E --> F[AI code review]
  E --> G[Interviewer]
  D --> G
  H[Resume] --> I[Resume vs code check] --> G
  G -->|answer| J[Scored against the real code]
  J -->|vague| K[Follow-up question]
  J --> L[Report + study plan]
```

- **The code is only read, never run.** Repos are downloaded with `git clone --depth 1` (no symlinks, no hooks), or as a tarball that is extracted safely (no paths outside the folder, size limits).
- **Static first, AI second.** Every score comes from deterministic checks you can verify. The AI adds the human-level review and writes questions; if it's busy or there's no key, everything still works.
- **Free AI that doesn't break.** Gemini first, Groq as backup. Busy models (429/503) and retired ones (404) are skipped automatically; the app never crashes on an AI error.
- **Security of the app itself:** answers are treated as data, not instructions (prompt-injection guard), local folders can't be read when hosted publicly, and POSTs are rate-limited per IP.

## Run it

```bash
git clone https://github.com/elijaharasavilli/reporound && cd reporound
python -m venv .venv && .venv\Scripts\activate      # Mac/Linux: source .venv/bin/activate
pip install -e .
copy .env.example .env                              # Mac/Linux: cp; add a free Gemini key
reporound                                           # opens http://127.0.0.1:8090
```

From the terminal:

```bash
reporound review pallets/click                    # one repo
reporound review C:\Projects\my-app                 # a folder on your computer, before you push
reporound profile octocat                         # every public repo + portfolio score
reporound review . --md > FIXES.md                  # fix list as a Markdown checklist
reporound review . --no-ai --fail-under 85          # CI gate: fail the build below 85
reporound review . --prompts > FIX-PROMPTS.md       # one fix prompt per problem, for your coding agent
```

```bash
reporound review . --plan                           # what to fix first in 15 minutes, 1 hour or 3 hours
reporound friend octocat your-friend                # compare two GitHub names, or two repos
reporound weekly --preview octocat --language Telugu --pdf week.pdf   # a weekly report, without Telegram
```

Review a repo again after fixing and the terminal also prints what you fixed and what is new since last time.

## The weekly check on Telegram

`reporound weekly` is a small bot for a computer or server that stays on. Every Monday at 9 it reads the public repos of each person
with the rules (no AI key, no cost) and sends a short message and a PDF. Nobody can join alone: the first start prints a link that
makes you the owner, and `/add name` gives you a link for exactly one person. `/stop` deletes everything about a person.
If the computer was off on Monday, the report comes later, until Wednesday. Setup is in [START-HERE.md](START-HERE.md).

PDF files need two more packages: `pip install -e ".[pdf]"`.

**Honest limits:** the minutes are a guess for doing it by hand. A new RepoRound version can move a score without any change in your
code; the card and the report say so when that happens.

## Use it inside Claude (MCP)

RepoRound is also an MCP server, so Claude (Desktop or Code) can review a repo, read the fix list and
interview you, right in the chat. The best part is the fix loop: Claude reviews, fixes the top problems
in your code, reviews again and tells you how far the score moved.

```bash
pip install -e ".[mcp]"
```

**Claude Desktop:** Settings, Developer, Edit Config, then add this to `claude_desktop_config.json`
and restart Claude Desktop:

```json
{
  "mcpServers": {
    "reporound": {
      "command": "C:\\Projects\\reporound\\.venv\\Scripts\\reporound-mcp.exe"
    }
  }
}
```

**Claude Code:**

```bash
claude mcp add reporound -- C:\Projects\reporound\.venv\Scripts\reporound-mcp.exe
```

On Mac or Linux the command is `/path/to/reporound/.venv/bin/reporound-mcp`. Put your Gemini key in
`.env` (or pass `use_ai=false`) and the server works the same as the web app, with the same history.

| Tool | What it does |
|---|---|
| `review_repo` | Review a GitHub repo (`owner/name`) or a folder on your computer |
| `review_profile` | Review every public repo of a user, with a portfolio score |
| `get_fix_plan` | The best repairs for the minutes you have, and the score after them |
| `get_fix_prompts` | One ready-to-run fix prompt per problem |
| `compare_with_last` | Score change, what you fixed, what is new |
| `list_reviews` | Your past reviews |
| `start_interview`, `answer_question`, `finish_interview` | A mock interview on your own code, with a report at the end |

Try: *"Review C:\Projects\my-app with RepoRound, fix the top 3 problems, then review again."*

## Use it in your own CI (GitHub Action)

Add this to `.github/workflows/reporound.yml` in any repo:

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
          fail-under: "70"          # optional: fail the build below 70/100
          # gemini-api-key: ${{ secrets.GEMINI_API_KEY }}   # optional: add the AI reviewer
```

The score and the full fix list appear in the run's summary page. The step also outputs `score` for later steps.
RepoRound's own CI uses this Action on itself and must stay at 85 or more.

## Put it online (Render, free)

1. On [render.com](https://render.com) choose **New > Blueprint** and pick your copy of this repo. Render reads `render.yaml`.
2. Paste `GEMINI_API_KEY` or `GROQ_API_KEY` when it asks. For `GITHUB_TOKEN` make a fine-grained token with **public repositories
   (read-only)**: it only raises GitHub's hourly limit. Everything also works if you leave all three empty, without AI notes.
3. Open the address Render shows. The first visit after a quiet time takes about a minute, because free servers sleep.

A finished review is ready on the first page, so nobody has to wait to see what it does.

Online it runs in public mode: no local folders, no private repos, and each visitor sees only their own reviews and interviews.
The free server forgets everything when it restarts.

## Is the second check any good? Measure it

```bash
python evals/review_eval.py
```

The test has 24 claims. Twelve point at a real bug. The other twelve are the same sentences about code that is already correct,
so the checker can only be right by reading the code. You get two numbers: how many real bugs it kept and how many false alarms
it removed. It uses your own free key (about 6 calls) and saves every answer in `evals/results.json`.

Result on 28 December 2026, three runs in a row, with free models (Gemini 3.8 Flash first, gpt-oss-120b on Groq as the backup):

| Run | Claims checked | Real bugs kept | False alarms removed | Wrong claims shown, before | after |
|---|---|---|---|---|---|
| 1 | 24 of 24 | 12 of 12 | 12 of 12 | 50% | 0% |
| 2 | 24 of 24 | 12 of 12 | 12 of 12 | 50% | 0% |
| 3 | 24 of 24 | 12 of 12 | 12 of 12 | 50% | 0% |

This is a small test with short pieces of code that I wrote myself, so it does not mean the review is always right. On a big real
repo the check is harder. Every answer is in [`evals/results.json`](evals/results.json).

## Tests

```bash
pip install -e ".[dev]" && pytest -q
```

131 tests: every check on purpose-built bad and good repos, safe tarball extraction (path traversal, links,
size), the AI client against a fake OpenAI-compatible server (busy, retired, bad JSON, no JSON mode),
the interview flow with and without AI (follow-ups, limits, self-scoring), the resume check, the web API
end to end, fix prompts (they never repeat a leaked key), before/after comparison, the fix plan (its promised score is checked by doing the repair), all four languages, the PDF,
the weekly check against a pretend Telegram, the CLI, the MCP server (every tool, the fix loop and a full interview), the Action file
(inputs only reach the script through environment variables). CI runs on Linux and Windows with Python 3.10 and 3.12, and **RepoRound reviews
its own code on every push** and fails below 85/100.

## Project layout

| Path | What |
|---|---|
| `reporound/github.py` | List repos, repo details, safe download |
| `reporound/scan.py` | Walk files, languages, tests (respects .gitignore for local folders) |
| `reporound/review.py`, `rules.py` | The checks, the scoring and the rule tables |
| `reporound/digest.py` | What the interviewer knows: stack, endpoints, key code |
| `reporound/llm.py` | Gemini → Groq client that never raises |
| `reporound/interview.py` | Questions, follow-ups, scoring, report (AI and no-AI) |
| `reporound/resume.py` | Resume vs code |
| `reporound/service.py`, `store.py` | Glue, background jobs, SQLite history |
| `reporound/web.py`, `static/` | FastAPI + the single-page UI (red pen design, no build step, fonts bundled; drawings in `art.js`) |
| `reporound/prompts.py` | Fix prompts for coding agents |
| `reporound/plan.py`, `simple.py`, `words.json` | Fix plan by time, and the simple words in four languages |
| `reporound/friend.py` | The comparison with a friend |
| `reporound/pdf.py`, `fonts/` | PDF reports |
| `reporound/weekly.py`, `bot.py`, `telegram.py`, `people.py` | The weekly check |
| `reporound/compare.py` | Before / after between two reviews |
| `reporound/cli.py` | Command line |
| `reporound/mcp_server.py` | The MCP server for Claude |
| `action.yml` | The GitHub Action |

Built by [Elijah Arasavilli](https://github.com/elijaharasavilli). MIT licence.
