# Changelog

## 1.4.1 (2 Jan 2027)

- Fewer false alarms: a password as a default value inside a test, and the copy of a script that GitHub Pages serves from `docs/`.

## 1.4.0 (2 Jan 2027)

- **Fix plan by time.** Choose 15 minutes, 1 hour or 3 hours and see what to fix first and the score you would reach. Each problem now
  shows how far the score really moves. Before, it showed the points inside its own category.
- **Simple words** for every problem in English, Telugu, Hindi and Tamil, also read aloud, without an AI key.
- **With a friend.** Two people or two repos side by side: what to take over, what to show, what to do together.
- **Before and after card** from the first review to now. **PDF** of any review.
- **Weekly check** (`reporound weekly`): a private Telegram bot with a short report and a PDF every Monday.
- A sample key that is only the alphabet or 1234567890 is no longer called a leaked key.
- New for Claude: `get_fix_plan`. New in the terminal: `--plan`, `friend`, `weekly --preview`.

## 1.3.1 (29 Dec 2026)

- **A wrong or expired GITHUB_TOKEN no longer stops a review.** RepoRound asks again without it and the first page tells you.
  Before, it only said "GitHub said 401".
- **Big repos can be reviewed.** Pictures, videos, data, models and committed node_modules folders are left out of the download,
  only their names are kept. Before, a repo over 60 MB (30 MB online) was refused. If the code and text alone are over the
  limit, the most important files are read first and the review says how many were not.
- The repo named like its owner is a profile page, not a project. A profile review leaves it out, and alone only its README is checked.
- Browsers now ask for newer files after an update, so nobody sees an old page.

## 1.3.0 (29 Dec 2026)

- **Fewer false alarms.** A library copied into the repo as one file (three.js, jsQR) no longer counts as your code.
  Random numbers with a fixed seed or in sample data, and demo passwords, are no longer security problems. A plain
  website that imports no package is not asked for a dependency file. A loop variable that is never used is a small note.
- **Your own reasons count.** `// reporound: ok, <reason>` next to a JavaScript warning you checked removes it from the fix
  list. The review shows how many there are, so nothing is hidden. For Python, ruff's `# noqa: RULE` already worked.
- When the AI says that something is "never used", RepoRound first looks for it in the file, and removes the claim if it is used.
- **More repos at once.** A profile review reads up to 30 repos on your computer (12 before) and 15 online (6 before,
  `REPOROUND_PROFILE_LIMIT`). It also names the repos it left out.
- When GitHub's hourly limit is reached online, the message says what to do as a visitor.
- The examples on the first page and the finished review use neutral repos and an invented project, weather-bot.

## 1.2.0 (24 Dec 2026)

- **Safe to put online.** With `REPOROUND_PUBLIC=1` every visitor sees only their own list, and an interview (your answers,
  your resume) opens only in the browser that gave it. Before, everybody on a shared server saw everybody's interviews.
- A GitHub token on the server can no longer open a private repo for a visitor. Online, only public repos are read.
- The limit per visitor now uses the real address. Before, a made-up `X-Forwarded-For` header got around it.
- Online: at most 2 reviews at the same moment (the others wait), smaller repos only, a daily limit on AI use per visitor
  and in total, and a repo that did not change since its last review is not read again.
- Online, the first page links to a finished review of a real repo, ready at once (`scripts/make_example.py`).
- **The second check can be measured.** `evals/review_eval.py` gives it 24 claims: 12 real bugs and the same 12 claims
  about code that is already correct. It counts how many real bugs stay and how many false alarms go.

## 1.1.1 (23 Dec 2026)

- Review page: without an AI summary, the handwritten note no longer covers the category scores.

## 1.1.0 (22 Dec 2026)

- **RepoRound is now an MCP server.** Add it to Claude Desktop or Claude Code and Claude can review a repo or a
  local folder, read the fix prompts, compare with the last review and run a full mock interview, all in the chat.
  8 tools; install with `pip install -e ".[mcp]"` and run `reporound-mcp`. Errors come back as plain sentences
  ("Review not found...") so Claude can fix its own mistake instead of seeing a blank error.
- **New red pen design.** The whole web app now looks like a senior engineer marked your code on paper: a cream desk,
  Fraunces headlines, handwritten notes in Caveat, a score stamp, red circles around weak categories and numbered
  fixes with the points each one is worth. The home page tells the story in four parts (the red pen, the second
  check, the interview, inside Claude). Built for phones first and for laptops, with motion that turns off when the
  phone asks for reduced motion.
- **Share card.** One button on a review saves a 1200 x 630 picture of your score for LinkedIn or X.
- The review page shows your score trend for that repo and a sticky note with what to do next.
- Fonts: Fraunces, Inter and Caveat added (all OFL, bundled, no Google Fonts calls); Archivo removed.
- 65 tests.

## 1.0.4 (22 Dec 2026)

- A demo video in the README (a GitHub video upload, YouTube or Loom) now counts as the demo, found by reviewing
  AutoReel: bots, laptop tools and CLIs can't run on a website, and a short video is the proof a recruiter can click.
  Repos with neither a live link nor a video still get the finding, and its fix now says what to do for both kinds.
- **The AI reviewer's claims are now checked against the code.** On real repos the first AI pass often "found"
  problems the code already handles (a retry that was right there, a SQLite database the file never used). Now the
  reviewer must quote the code that proves each point, and one more AI call gets every claim with the real lines
  around it and answers real, false or unsure. False points are removed (listed under "The second check removed..."),
  unsure ones are marked "Not proven by the code", and real ones say "Checked against the code". If the check
  can't run, nothing is hidden.
- 58 tests.

## 1.0.3 (22 Dec 2026)

- Every review now saves which RepoRound version made it. The review page shows it, and the Markdown export
  ends with "Made with RepoRound 1.0.3". If a fixed false alarm still shows up, the version tells you the
  RepoRound you ran is an old copy that needs a restart or `pip install -e .`.
- 52 tests.

## 1.0.2 (22 Dec 2026)

- Fairer reviews of JavaScript and TypeScript repos, found by reviewing PathFinder:
  - `bun run test` (and `bun test`, `yarn run test`, `pnpm run test`, `deno test`) now counts as CI running tests.
  - Files written by tools (`*.gen.ts`, protobuf, Flutter codegen, or a header like "automatically generated")
    are no longer checked for long files, `any` or copy-paste. They are still checked for leaked keys.
  - A Firebase web config (`apiKey` next to an `authDomain` on firebaseapp.com) is not reported as a leaked key:
    it is public by design and Firestore rules protect the data. Any other Google key is still caught.
- 51 tests.

## 1.0.1 (22 Dec 2026)

- One more false alarm fixed, found by reviewing CampusBot: two files that import the same long list of names
  (one name per line) were reported as copy-paste code. Import lists are skipped now; real copied code is still found.
- 48 tests.

## 1.0.0 (22 Dec 2026)

- **Fix prompts.** Every problem (and every AI reviewer finding) has a "Copy fix prompt" button: a ready prompt
  for Claude Code, Cursor, Copilot or Codex with the file and line, the fix, rules (smallest change, keep the public
  API, add a test) and how to prove it worked. "Copy all fix prompts" and `reporound review . --prompts` give the
  whole list as FIX-PROMPTS.md. Prompts about leaked keys never contain the key.
- **Before / after.** A new review of the same repo shows the score change, what you fixed, what is new and how
  each category moved, on the review page, in the terminal, and at `/api/reviews/{id}/compare(.md)`.
- **GitHub Action.** `uses: elijaharasavilli/reporound@v1` reviews any repo in CI, writes the score and fix list to
  the job summary, can fail the build below a score, and outputs `score`. RepoRound's own CI now reviews itself with it.
- **Fewer false alarms, found by reviewing real repos:**
  - A link like `#ask-indias-data` was taken for an OpenAI key (`sk-...`). Keys must now start a word and contain digits.
  - Sample database URLs (`postgresql://user:password@host/db`) are no longer reported as leaked passwords.
  - Constants like `TOKEN_URL = "https://..."` are no longer reported as hardcoded passwords.
  - The stack is read from the files that exist (a rules file mentioning `.java` no longer makes a repo "Java").
  - Showcase repos with no source code: code and test checks are skipped (shown as n/a), one finding explains why,
    and the score is capped at 69.
  - GitHub settings (topics, description, live link) get plain steps instead of a coding agent prompt, and
    copy-paste findings name both places.
- CI runs with read-only permissions. A harmless test warning from the FastAPI test client is silenced.
- 46 tests (was 34).

## 0.1.0 (11 Dec 2026)

First version: Repo Review (6 categories, fix list, AI code review), whole-profile review, mock interviews
(6 rounds, voice or text, follow-ups, scoring, report), resume vs code, progress history.
