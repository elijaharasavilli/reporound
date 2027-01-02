/* RepoRound UI: plain JavaScript, no build step. Hash routes:
   #/  #/job/:id  #/review/:id  #/profile/:job  #/setup/:ids  #/interview/:id  #/report/:id  #/history  #/friend */
"use strict";

const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const view = $("#view");
let STATUS = { ai: false, languages: ["English"], rounds: {}, local_allowed: true };
let pollTimer = null;
let recog = null;

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ago = (ts) => {
  const s = Date.now() / 1000 - ts;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(ts * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" });
};
const gradeOf = (n) => (n >= 85 ? "A" : n >= 70 ? "B" : n >= 55 ? "C" : n >= 40 ? "D" : "F");
const tone = (n, max = 100) => (n / max >= 0.7 ? "var(--pass)" : n / max >= 0.5 ? "var(--hi)" : "var(--red)");

async function api(path, opts = {}) {
  const init = { ...opts, headers: { ...(opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json" } : {}) } };
  if (opts.body && !(opts.body instanceof FormData)) init.body = JSON.stringify(opts.body);
  let r;
  try { r = await fetch(path, init); } catch { throw new Error("Can't reach RepoRound. Is the server still running in your terminal?"); }
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (!r.ok) {
    const d = data && data.detail;
    throw new Error(typeof d === "string" ? d : Array.isArray(d) ? d.map((x) => x.msg).join("; ") : `Request failed (${r.status})`);
  }
  return data;
}

function toast(msg) {
  const t = document.createElement("div");
  t.className = "toast"; t.textContent = msg; t.setAttribute("role", "status");
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 2400);
}
async function copy(text, msg = "Copied") {
  try { await navigator.clipboard.writeText(text); toast(msg); }
  catch { const a = document.createElement("textarea"); a.value = text; document.body.appendChild(a); a.select(); document.execCommand("copy"); a.remove(); toast(msg); }
}
function stopAll() {
  clearTimeout(pollTimer); pollTimer = null;
  if (recog) { try { recog.stop(); } catch {} recog = null; }
  if (window.speechSynthesis) speechSynthesis.cancel();
}
const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
let revealer = null;
function render(html) {
  view.innerHTML = html; view.focus({ preventScroll: true }); window.scrollTo(0, 0);
  // Sections fade up and the red pen draws as they scroll into view.
  revealer?.disconnect();
  const items = $$(".reveal", view);
  if (!items.length) return;
  if (reduced() || !("IntersectionObserver" in window)) { items.forEach((el) => el.classList.add("seen")); return; }
  revealer = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("seen"); revealer.unobserve(e.target); } }), { threshold: .18 });
  items.forEach((el) => revealer.observe(el));
}
window.addEventListener("scroll", () => $("#top")?.classList.toggle("scrolled", window.scrollY > 8), { passive: true });
function errorBox(e) { return `<div class="err" role="alert">${esc(e.message || e)}</div>`; }

/* ---------------- router ---------------- */
async function route() {
  stopAll();
  const [, name = "", arg = ""] = location.hash.split("/");
  $$("[data-nav]").forEach((a) => a.classList.toggle("on", a.dataset.nav === (["history", "friend"].includes(name) ? name : "home")));
  view.dataset.page = name || "home";
  try {
    if (!name) return await home();
    if (name === "job") return await job(arg);
    if (name === "review") return await reviewPage(arg);
    if (name === "profile") return await profile(arg);
    if (name === "setup") return await setup(decodeURIComponent(arg).split(",").filter(Boolean));
    if (name === "interview") return await interview(arg);
    if (name === "report") return await report(arg);
    if (name === "history") return await history();
    if (name === "friend") return await friendPage(arg);
    location.hash = "#/";
  } catch (e) { render(`<h2>That didn't work</h2>${errorBox(e)}<p><a href="#/">Back to start</a></p>`); }
}
window.addEventListener("hashchange", route);

/* ---------------- home ---------------- */
function spark(history) {
  const pts = history.slice(-8).map((h) => h.score);
  if (pts.length < 2) return "";
  const w = 90, h = 26, max = 100;
  const d = pts.map((v, i) => `${(i / (pts.length - 1)) * (w - 4) + 2},${h - 3 - (v / max) * (h - 6)}`).join(" ");
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" aria-label="Score history: ${pts.join(", ")}"><polyline points="${d}" fill="none" stroke="var(--red)" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
}

async function home() {
  const [reviews, sessions] = await Promise.all([api("/api/reviews").catch(() => []), api("/api/interviews").catch(() => [])]);
  const langs = STATUS.languages.map((l) => `<option>${esc(l)}</option>`).join("");
  render(`
  <section class="hero">
    <div class="hero-copy">
      <p class="kicker">Code review · score · mock interview</p>
      <h1>Your code, marked up like a <span class="u-pen">real<svg viewBox="0 0 400 26" preserveAspectRatio="none" aria-hidden="true"><path class="draw" d="M4 16 C 90 4, 230 24, 396 8" fill="none" stroke="#C8321E" stroke-width="6" stroke-linecap="round" vector-effect="non-scaling-stroke"/></svg></span> review.</h1>
      <p class="lede">RepoRound reads your GitHub like a senior engineer with a red pen. It circles the exact lines to fix, scores the repo, then interviews you on the code you actually wrote.</p>
      <form class="ask" id="ask" autocomplete="off">
        <label class="sr" for="target">GitHub username, repo link${STATUS.local_allowed ? " or folder" : ""}</label>
        <input id="target" type="text" required placeholder="github.com/your-name" aria-label="GitHub username, repo link or folder">
        <button class="btn" id="go">Review it</button>
      </form>
      <div class="examples">Try <button type="button" data-ex="octocat">octocat</button> (all repos) or <button type="button" data-ex="pallets/click">pallets/click</button> (one repo)${STATUS.local_allowed ? ", or paste a folder path" : ""}${STATUS.public ? `<br><a href="#/review/example">See a finished review first</a>` : ""}</div>
      ${STATUS.token_refused && !STATUS.public ? `<p class="online-note"><strong>GitHub refused your GITHUB_TOKEN</strong> (wrong, expired or deleted). RepoRound goes on without it, with 60 questions an hour. Put a new one in .env and start again.</p>` : ""}
      <div class="ask-opts">
        <label class="check"><input type="checkbox" id="use-ai" ${STATUS.ai ? "checked" : "disabled"}> AI reviewer ${STATUS.ai ? "(checked against your code)" : STATUS.public ? "(off on this server)" : "(add a free Gemini key to turn on)"}</label>
        <label class="check">Feedback in <select id="lang" aria-label="Feedback language">${langs}</select></label>
      </div>
    </div>
    ${heroArt()}
  </section>
  ${STATUS.public ? `<p class="online-note">You are on the shared online version. It reads public repos only. Your interviews open only in this browser, and the server forgets everything when it restarts, so download what you want to keep.${STATUS.ai ? " AI reviews are limited each day because the keys are free ones." : ""} For no limits, <a href="https://github.com/elijaharasavilli/reporound#run-it" target="_blank" rel="noopener">run it on your computer</a>.</p>` : ""}
  ${reviews.length || sessions.length ? `<section class="desk-list">
    <div class="section-head"><h2>On your desk</h2>${reviews.length ? `<a href="#/history" class="small">All progress</a>` : ""}</div>
    ${reviews.length ? `<ul class="rows">${reviews.slice(0, 8).map((r) => `
      <li><div class="score-chip" style="color:${tone(r.score)}">${r.score}<small>${gradeOf(r.score)}</small></div>
        <div><a class="name" href="#/review/${r.id}">${esc(r.repo)}</a><div class="sub">Reviewed ${ago(r.created)}${r.history.length > 1 ? `, ${r.history.length} times: ${r.history.map((h) => h.score).join(" → ")}` : ""}</div></div>
        <div>${spark(r.history)}</div></li>`).join("")}</ul>` : ""}
    ${sessions.length ? `<div class="section-head" style="margin-top:3rem"><h2>Interviews</h2></div><ul class="rows">${sessions.slice(0, 5).map(sessionRow).join("")}</ul>` : ""}
  </section>` : ""}
  ${storySections()}`);
  $$("[data-ex]").forEach((b) => b.addEventListener("click", () => { $("#target").value = b.dataset.ex; $("#target").focus(); }));
  $("#to-top").addEventListener("click", (ev) => { ev.preventDefault(); window.scrollTo({ top: 0, behavior: reduced() ? "auto" : "smooth" }); setTimeout(() => $("#target").focus({ preventScroll: true }), reduced() ? 0 : 500); });
  $("#ask").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const btn = $("#go"); btn.disabled = true; btn.textContent = "Starting…";
    try {
      const r = await api("/api/review", { method: "POST", body: { target: $("#target").value.trim(), use_ai: $("#use-ai").checked, language: $("#lang").value } });
      sessionStorage.setItem("job-mode-" + r.job, r.mode);
      if (r.note) toast(r.note);
      location.hash = `#/job/${r.job}`;
    } catch (e) { btn.disabled = false; btn.textContent = "Review it"; $(".err")?.remove(); $("#ask").insertAdjacentHTML("afterend", errorBox(e)); }
  });
}

function sessionRow(s) {
  const done = s.status === "done";
  return `<li><div class="score-chip" style="color:${done ? tone(s.overall ?? 0) : "var(--chalk-dim)"}">${done ? s.overall ?? "–" : "…"}<small>${done ? esc(s.verdict || "") : "open"}</small></div>
    <div><a class="name" href="#/${done ? "report" : "interview"}/${s.id}">${esc(s.round)}</a><div class="sub">${esc(s.repos.map((r) => r.split("/").pop()).join(", "))}, ${ago(s.created)}, ${s.answered}/${s.questions} answered</div></div>
    <div></div></li>`;
}

/* ---------------- job progress ---------------- */
async function job(id) {
  const mode = sessionStorage.getItem("job-mode-" + id) || "repo";
  render(`<div class="working"><h2 id="w-title">Reading the code…</h2><div class="bar ${mode === "user" || mode === "friend" ? "" : "indet"}"><i id="w-bar"></i></div>
    <p class="muted" id="w-now">Downloading the repo</p>
    <ul class="steps"><li>Downloading the latest code (it's only read, never run)</li><li>Checking security, tests, code quality and the README</li>
    ${STATUS.ai ? "<li>An AI senior engineer reads the key files and writes the drawbacks</li>" : ""}<li>Scoring and sorting the fix list by impact</li></ul></div>`);
  const tick = async () => {
    let j;
    try { j = await api(`/api/jobs/${id}`); } catch (e) { render(`<h2>Review stopped</h2>${errorBox(e)}<p><a href="#/">Try again</a></p>`); return; }
    if (j.status === "error") { render(`<h2>Couldn't review that</h2>${errorBox(j.error)}<p><a href="#/">Try another</a></p>`); return; }
    if (j.status === "done") {
      if (j.kind === "friend") { location.hash = `#/friend/${id}`; return; }
      if (j.kind === "user") { location.hash = `#/profile/${id}`; return; }
      location.hash = `#/review/${j.results[0].id}`; return;
    }
    if (j.kind !== "repo" && j.kind !== "local") {
      $("#w-title").textContent = `Reviewing ${j.total} repos…`;
      $("#w-bar").style.width = `${Math.round((100 * j.done) / Math.max(j.total, 1))}%`;
      $("#w-now").textContent = j.current ? `${j.done + 1} of ${j.total}: ${j.current}` : "Listing public repos";
    } else if (j.current) $("#w-now").textContent = j.current;
    pollTimer = setTimeout(tick, 1200);
  };
  tick();
}

/* ---------------- review ---------------- */
function whereLinks(repo, where, isLocal) {
  if (!where?.length) return "";
  return `<div class="where">${where.slice(0, 5).map((w) => {
    const m = /^(.*?):(\d+)$/.exec(w.split(" = ")[0]);
    const path = m ? m[1] : w, line = m ? m[2] : "";
    return isLocal ? `<span>${esc(w)}</span>` : `<a href="https://github.com/${esc(repo)}/blob/HEAD/${encodeURI(path)}${line ? "#L" + line : ""}" target="_blank" rel="noopener">${esc(w)}</a>`;
  }).join("")}</div>`;
}

function changesHTML(c) {
  if (!c || c.first) return "";
  const sign = c.delta > 0 ? "+" : "";
  const list = (items, cls, word) => items.length ? `<ul class="changes ${cls}">${items.map((f) => `<li><b>${word}</b> ${esc(f.title)}</li>`).join("")}</ul>` : "";
  const moved = Object.entries(c.categories).filter(([, v]) => v.delta).map(([k, v]) => `${esc(k)} ${v.delta > 0 ? "+" : ""}${+v.delta.toFixed(1)}`);
  return `<section class="since" aria-label="Changes since the last review">
    <div class="group-title"><h3>Since the last review: ${c.from_score} → ${c.to_score} (${sign}${c.delta})</h3><span class="muted small">${ago(c.from_created)}</span></div>
    ${c.fixed.length || c.new.length ? "" : `<p class="muted small">Same problems as last time. Fix one from the list below, then review again.</p>`}
    ${list(c.fixed, "fixed", "Fixed")}${list(c.new, "added", "New")}
    ${moved.length ? `<p class="muted small">${moved.join(" · ")}</p>` : ""}
  </section>`;
}

async function reviewPage(id) {
  const [r, prompts, changes, all, plan, journey] = await Promise.all([api(`/api/reviews/${id}`), api(`/api/reviews/${id}/prompts`).catch(() => null),
    api(`/api/reviews/${id}/compare`).catch(() => null), api("/api/reviews").catch(() => []),
    api(`/api/reviews/${id}/plan?language=${simpleLang()}`).catch(() => null), api(`/api/reviews/${id}/journey`).catch(() => null)]);
  const d = r.data, ai = d.ai || {}, sample = d.repo.startsWith("sample/"), local = sample || d.repo.startsWith("local/");
  const manual = new Set(prompts?.manual || []);
  const promptBtn = (kind, i) => prompts ? `<button type="button" class="btn ghost small copy-prompt" data-kind="${kind}" data-i="${i}">${kind === "findings" && manual.has(i) ? "Copy steps (GitHub setting)" : "Copy fix prompt"}</button>` : "";
  const cats = Object.entries(d.categories).map(([k, c]) => {
    if (c.skipped) return `<div class="cat skipped"><span class="cn">${esc(k)}</span><span class="cv">n/a</span></div>`;
    const pct = c.score / c.max, cls = pct >= .999 ? "full" : pct >= .7 ? "ok" : pct >= .5 ? "mid" : "low";
    return `<div class="cat ${cls}"><span class="cn">${esc(k)}</span><span class="cv">${+c.score.toFixed(1)} / ${c.max}</span></div>`;
  }).join("");
  const delta = d.previous_score != null ? d.score - d.previous_score : null;
  const note = delta == null ? (d.score >= 95 ? "Ready to pin!" : "First review. Fix the list, then review again.")
    : delta > 0 ? `+${delta} since last time.${d.score >= 95 ? " Ready to pin!" : " Nearly there!"}` : delta < 0 ? `${delta} since last time. Check what's new.` : "Same as last time.";
  const groups = [["high", "Fix these first"], ["medium", "Fix next"], ["low", "Small polish"]];
  const findingHTML = (f) => `<li class="finding ${f.severity}" id="f-${d.findings.indexOf(f)}"><details ${f.severity === "high" ? "open" : ""}>
      <summary><span class="ttl">${esc(f.title)}</span><span class="meta"><b>${f.severity}</b>${pointsOf(plan, d.findings.indexOf(f), f)}</span></summary>
      <div class="body">${simpleHTML(plan, d.findings.indexOf(f))}<p>${esc(f.detail)}</p><div class="fix"><strong>Fix:</strong> ${esc(f.fix)}</div>${whereLinks(d.repo, f.where, local)}${promptBtn("findings", d.findings.indexOf(f))}</div></details></li>`;
  const checkHTML = (x) => x.check === "real" ? `<span class="checked">Checked against the code</span><span class="why-check">${esc(x.check_why || "")}</span>`
    : x.check === "unsure" ? `<span class="notproven">Not proven by the code</span><span class="why-check">Check it yourself. ${esc(x.check_why || "")}</span>` : "";
  const stack = (d.stack || []).filter((s) => !["Git", "Linux"].includes(s)).slice(0, 8);
  const hist = (all.find((x) => x.repo.toLowerCase() === d.repo.toLowerCase())?.history || []).map((h) => h.score);
  const when = new Date(r.created * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  render(`
  <div class="review-desk">
    <article class="marked" aria-label="Review of ${esc(d.repo)}">
      <p class="paper-meta">Review · ${esc(d.repo)} · ${esc(when)}${d.version ? ` · RepoRound ${esc(d.version)}` : ""}</p>
      <h1 class="paper-title">${esc(d.repo.split("/").pop())}</h1>
      <div class="paper-links">${local ? `<span class="muted">${sample ? "An invented sample project" : "Folder on this computer"}</span>` : `<a href="${esc(d.url)}" target="_blank" rel="noopener">Open on GitHub</a>`}<span class="muted">${d.stats.lines_of_code.toLocaleString()} lines · ${d.stats.tests} tests</span></div>
      ${stamp("Score", d.score, `Grade ${d.grade}`, `g-${d.grade}`)}
      <p class="pen-note">${esc(note)}</p>
      ${ai.verdict ? `<p class="verdict">${esc(ai.verdict)}${ai.best_part ? `<span class="best">Best part: ${esc(ai.best_part)}</span>` : ""}</p>` : ""}
      <div class="cats">${cats}</div>
      ${changesHTML(changes)}
      ${planHTML(plan)}
      ${d.strengths.length ? `<ul class="good-list">${d.strengths.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>` : ""}
      ${groups.map(([sev, title]) => {
        const fs = d.findings.filter((f) => f.severity === sev);
        return fs.length ? `<div class="group-title"><h3>${title}</h3><span class="muted small">${fs.length} ${fs.length === 1 ? "item" : "items"}</span></div><ul class="findings">${fs.map(findingHTML).join("")}</ul>` : "";
      }).join("") || `<div class="group-title"><h3>Nothing to fix</h3></div><p class="hand" style="font-size:1.8rem;margin:1rem 0 0">Clean. Now see if you can explain it: take the interview.</p>`}
      ${ai.drawbacks?.length ? `<div class="group-title"><h3>The AI reviewer's notes</h3><span class="muted small">${esc(ai.by || "")}</span></div>
        <ul class="findings">${ai.drawbacks.map((x) => `<li class="finding ${x.severity}"><details open><summary><span class="ttl">${esc(x.title)}</span><span class="meta"><b>${x.severity}</b>${esc(x.severity)}</span></summary>
          <div class="body"><p>${esc(x.why)}</p><div class="fix"><strong>Fix:</strong> ${esc(x.fix)}</div>${x.file ? whereLinks(d.repo, [x.file], local || !x.file_seen) : ""}${checkHTML(x)}${promptBtn("drawbacks", ai.drawbacks.indexOf(x))}
          ${x.file_seen === false ? `<span class="redpen">The AI named a file it wasn't shown. Double-check this one.</span>` : ""}</div></details></li>`).join("")}</ul>` : ""}
      ${ai.dropped?.length ? `<details class="dropped"><summary>The second check removed ${ai.dropped.length} AI point${ai.dropped.length === 1 ? "" : "s"} that the code already handles</summary><ul>${ai.dropped.map((x) => `<li><s>${esc(x.title)}</s>: ${esc(x.why)}</li>`).join("")}</ul></details>` : ""}
      ${ai.missing?.length ? `<div class="group-title"><h3>What a real product like this usually has</h3></div><ul class="qlist">${ai.missing.map((m) => `<li>${esc(m)}</li>`).join("")}</ul>` : ""}
      ${ai.interview_questions?.length ? `<div class="group-title"><h3>They will ask you</h3></div><ol class="qlist">${ai.interview_questions.map((q) => `<li>${esc(q)}</li>`).join("")}</ol>` : ""}
      ${!STATUS.ai ? `<p class="muted small" style="margin-top:2.4rem">Add a free Gemini key to .env to also get the AI reviewer's notes, each checked against your code. Steps are in START-HERE.md.</p>` : ""}
    </article>
    <aside class="desk" aria-label="Next steps">
      <div class="note-dark"><p class="kicker">Next · mock interview</p><p class="big">Questions about the code on this paper.</p><p class="small" style="color:#C9C1B2;margin:.5rem 0 0">Voice or text. About 15 minutes.</p>
        <a class="btn" href="#/setup/${r.id}">Interview me on this repo</a></div>
      <div class="note-paper"><p class="kicker">Your score over time</p>${miniTrend(hist.length ? hist : [d.score])}
        <dl class="facts"><dt>Stack</dt><dd>${esc(stack.join(", ") || d.stats.main_language || "–")}</dd><dt>Reviewed</dt><dd>${ago(r.created)}</dd></dl></div>
      <div class="note-sticky"><h3>Show it off</h3>
        <button class="btn ink small" id="share" type="button">Save share card for LinkedIn</button>
        ${journey && !journey.first && journey.delta > 0 ? `<button class="btn small" id="before-after" type="button">Save before and after card (${journey.from_score} → ${journey.to_score})</button>` : ""}
        ${STATUS.pdf ? `<a class="btn ghost small" id="as-pdf" href="/api/reviews/${r.id}/report.pdf?language=${simpleLang()}" download>Save as PDF</a>` : ""}
        ${prompts && (d.findings.length || ai.drawbacks?.length) ? `<button class="btn ghost small" id="copy-prompts" type="button">Copy all fix prompts</button>` : ""}
        <button class="btn ghost small" id="copy-md" type="button">Copy fix list as Markdown</button>
        ${STATUS.public ? `<button class="btn ghost small" id="copy-link" type="button">Copy link to this review</button>` : ""}
        ${local ? "" : `<button class="btn ghost small" id="again" type="button">Review again after fixing</button>`}</div>
    </aside>
  </div>`);
  $("#share").addEventListener("click", () => shareCard(d).catch((e) => toast(`Couldn't make the card: ${e.message}`)));
  $("#before-after")?.addEventListener("click", () => beforeAfterCard(journey).catch((e) => toast(`Couldn't make the card: ${e.message}`)));
  planEvents(id, plan);
  $("#copy-link")?.addEventListener("click", () => copy(location.href, "Link copied. Anyone can open it until the server restarts."));
  $("#copy-md").addEventListener("click", async () => copy(await api(`/api/reviews/${id}/markdown`), "Fix list copied. Paste it into a GitHub issue."));
  $("#copy-prompts")?.addEventListener("click", async () => copy(await api(`/api/reviews/${id}/prompts.md`), "All fix prompts copied. Give your coding agent one at a time."));
  $$(".copy-prompt").forEach((b) => b.addEventListener("click", (ev) => {
    ev.preventDefault();
    copy(prompts[b.dataset.kind][+b.dataset.i], "Fix prompt copied. Paste it into Claude Code, Cursor or Copilot.");
  }));
  $("#again")?.addEventListener("click", async () => {
    const j = await api("/api/review", { method: "POST", body: { target: d.repo, mode: "repo", use_ai: STATUS.ai, language: "English" } });
    sessionStorage.setItem("job-mode-" + j.job, "repo"); location.hash = `#/job/${j.job}`;
  });
}

/* ---------------- profile (all repos of a user) ---------------- */
async function profile(jobId) {
  const j = await api(`/api/jobs/${jobId}`);
  const pf = j.portfolio || {};
  const ok = j.results.filter((r) => r.id).sort((a, b) => b.score - a.score);
  const failed = j.results.filter((r) => r.error);
  render(`
    <p class="kicker">Profile review</p><h2 style="margin-top:.8rem">Your GitHub, <em>marked up.</em></h2>
    ${pf.average != null ? `<div class="portfolio">${stamp("Average", pf.average, `${ok.length} repos`)}
      <div><p style="margin:0 0 .5rem">${pf.pin.length ? `<strong>Pin ${pf.pin.length === 1 ? "this" : `these ${pf.pin.length}`} on your profile:</strong> ${pf.pin.map((x) => esc(x.split("/").pop())).join(", ")}` : "<strong>No repo is ready to pin yet.</strong> Fix the urgent items below first."}</p>
      ${pf.hide.length ? `<p class="muted small" style="margin:0">Consider archiving or improving: ${pf.hide.map((x) => esc(x.split("/").pop())).join(", ")}. Weak repos pull a recruiter's impression down.</p>` : ""}</div></div>` : ""}
    ${pf.secrets?.length ? `<div class="alert"><strong>Possible leaked keys in ${pf.secrets.map((x) => esc(x.split("/").pop())).join(", ")}.</strong> Open the review, revoke those keys today, and remove them from git history.</div>` : ""}
    ${pf.fix_first?.length ? `<div class="group-title"><h3>Fix first, across all repos</h3></div><ul class="qlist">${pf.fix_first.map((f) => `<li><strong>${esc(f.repo.split("/").pop())}:</strong> ${esc(f.title)}</li>`).join("")}</ul>` : ""}
    <div class="group-title"><h3>Repos</h3><span class="muted small">Tick up to 3 to be interviewed on together</span></div>
    ${j.left_out?.length ? `<p class="muted small">Showing the ${j.results.length} repos you pushed to last, of ${j.results.length + j.left_out.length}. Not shown: ${j.left_out.map((x) => esc(x.split("/").pop())).join(", ")}. ${STATUS.public ? "Review one of them alone with its name, or run RepoRound on your computer to see more at once." : "Review one of them alone with its name."}</p>` : ""}
    <ul class="rows">${ok.map((r) => `<li class="pickrow"><input type="checkbox" class="pick" value="${r.id}" aria-label="Pick ${esc(r.repo)}">
      <div class="score-chip" style="color:${tone(r.score)}">${r.score}<small>${r.grade}</small></div>
      <div><a class="name" href="#/review/${r.id}">${esc(r.repo.split("/").pop())}</a><div class="sub">${esc(r.description || r.stack.join(", ") || r.language)}</div></div>
      <div class="sub">${r.high ? `<span style="color:var(--red)">${r.high} urgent</span>, ` : ""}${r.issues} to fix</div></li>`).join("")}</ul>
    ${failed.length ? `<p class="muted small">Skipped: ${failed.map((f) => `${esc(f.repo.split("/").pop())} (${esc(f.error)})`).join("; ")}</p>` : ""}
    <div class="sticky-bar"><span class="muted small" id="pick-n">Pick repos for your interview</span><button class="btn" id="go-int" disabled>Interview me on these</button></div>`);
  const update = () => {
    const picked = $$(".pick:checked");
    $$(".pick").forEach((c) => { c.disabled = !c.checked && picked.length >= 3; });
    $("#pick-n").textContent = picked.length ? `${picked.length} picked` : "Pick repos for your interview";
    $("#go-int").disabled = !picked.length;
  };
  $$(".pick").forEach((c) => c.addEventListener("change", update));
  ok.slice(0, 2).forEach((r) => { const c = $(`.pick[value="${r.id}"]`); if (c) c.checked = true; });
  update();
  $("#go-int").addEventListener("click", () => { location.hash = `#/setup/${$$(".pick:checked").map((c) => c.value).join(",")}`; });
}

/* ---------------- interview setup ---------------- */
const ROUND_INFO = {
  mixed: "Deep-dive, code review, scale and client questions, like a real round.",
  deep_dive: "How your code works and why you built it that way.",
  drawback: "The weak spots from your review. Defend or fix them.",
  scale: "10x users, costs, limits: system design on your own project.",
  fde: "Explain it to a non-technical client and handle a changed requirement.",
  resume: "The claims on your resume that your code doesn't prove yet.",
};
async function setup(ids) {
  const revs = (await Promise.all(ids.slice(0, 3).map((id) => api(`/api/reviews/${id}`).catch(() => null)))).filter(Boolean);
  if (!revs.length) { location.hash = "#/"; return; }
  const st = { round: "mixed", length: "standard", level: "fresher" };
  render(`
    <div class="page-head"><p class="kicker">Mock interview</p><h2 style="margin-top:.8rem">Set up your <em>interview.</em></h2>
    <p class="lede">The interviewer has read ${revs.length === 1 ? "this repo" : "these repos"}. Answer out loud with the mic, or type.</p></div>
    <div class="setup">
      <div class="repochips">${revs.map((r) => `<span class="repochip">${esc(r.repo.split("/").pop())} ${r.score}/100</span>`).join("")}</div>
      <div><h3 style="margin-bottom:.8rem">Round</h3><div class="rounds" role="group" aria-label="Round type">
        ${Object.entries(STATUS.rounds).map(([k, label]) => `<button type="button" class="round" data-round="${k}" aria-pressed="${k === "mixed"}"><strong>${esc(label)}</strong><span>${ROUND_INFO[k] || ""}</span></button>`).join("")}
      </div></div>
      <div class="row3">
        <div><h3 style="margin-bottom:.6rem">Length</h3><div class="seg" data-seg="length"><button type="button" data-v="quick" aria-pressed="false">4 questions</button><button type="button" data-v="standard" aria-pressed="true">6</button><button type="button" data-v="long" aria-pressed="false">8</button></div></div>
        <div><h3 style="margin-bottom:.6rem">Level</h3><div class="seg" data-seg="level"><button type="button" data-v="fresher" aria-pressed="true">Fresher</button><button type="button" data-v="junior" aria-pressed="false">1–3 years</button></div></div>
        <label class="field"><h3 style="color:var(--ink)">Feedback in</h3><select id="lang">${STATUS.languages.map((l) => `<option>${esc(l)}</option>`).join("")}</select></label>
      </div>
      <div><h3 style="margin-bottom:.6rem">Resume <span class="muted small" style="font-weight:400">(optional, needed for the Resume vs code round)</span></h3>
        <div class="drop"><div style="display:flex;gap:.7rem;flex-wrap:wrap;align-items:center"><label class="btn ghost small" style="cursor:pointer">Upload PDF<input type="file" id="cv-file" accept=".pdf,.txt,.md" hidden></label><span class="muted small" id="cv-status">or paste the text below</span></div>
        <textarea id="cv" placeholder="Paste your resume text here" style="min-height:6rem"></textarea></div></div>
      ${STATUS.ai ? "" : `<p class="muted small">No AI key yet, so questions come from your Repo Review and you'll score yourself with a checklist. Add a free Gemini key for questions written from your code and real scoring.</p>`}
      <div><button class="btn" id="start">Start the interview</button></div>
      <div id="start-err"></div>
    </div>`);
  const resumeRound = () => {
    const has = $("#cv").value.trim().length > 50;
    const b = $('[data-round="resume"]'); if (b) { b.disabled = !has; b.title = has ? "" : "Add your resume first"; }
    if (!has && st.round === "resume") $('[data-round="mixed"]').click();
  };
  $$(".round").forEach((b) => b.addEventListener("click", () => { st.round = b.dataset.round; $$(".round").forEach((x) => x.setAttribute("aria-pressed", x === b)); }));
  $$("[data-seg]").forEach((seg) => $$("button", seg).forEach((b) => b.addEventListener("click", () => { st[seg.dataset.seg] = b.dataset.v; $$("button", seg).forEach((x) => x.setAttribute("aria-pressed", x === b)); })));
  $("#cv").addEventListener("input", resumeRound); resumeRound();
  $("#cv-file").addEventListener("change", async (e) => {
    const f = e.target.files[0]; if (!f) return;
    $("#cv-status").textContent = "Reading…";
    const fd = new FormData(); fd.append("file", f);
    try { const r = await api("/api/resume", { method: "POST", body: fd }); $("#cv").value = r.text; $("#cv-status").textContent = `Read ${f.name}`; resumeRound(); }
    catch (err) { $("#cv-status").textContent = err.message; }
  });
  $("#start").addEventListener("click", async () => {
    const b = $("#start"); b.disabled = true; b.textContent = STATUS.ai ? "The interviewer is reading your code…" : "Preparing questions…";
    try {
      const s = await api("/api/interviews", { method: "POST", body: { review_ids: revs.map((r) => r.id), round: st.round, length: st.length, level: st.level, language: $("#lang").value, resume_text: $("#cv").value } });
      location.hash = `#/interview/${s.id}`;
    } catch (e) { b.disabled = false; b.textContent = "Start the interview"; $("#start-err").innerHTML = errorBox(e); }
  });
}

/* ---------------- interview room ---------------- */
const MIC = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>`;
const SPEAK = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" width="18" height="18"><path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/></svg>`;

function speak(text) {
  if (!window.speechSynthesis) return toast("Your browser can't read aloud.");
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = "en-IN"; u.rate = 1;
  const v = speechSynthesis.getVoices().find((x) => /en-IN/i.test(x.lang)) || speechSynthesis.getVoices().find((x) => /^en/i.test(x.lang));
  if (v) u.voice = v;
  speechSynthesis.speak(u);
}

function evalHTML(q, s) {
  const e = q.eval;
  const v = Math.round(e.score * 10);
  return `<div class="eval" id="eval">
    <div class="eval-head"><div class="dial" style="--v:${v};--dial-c:${tone(e.score, 10)}"><b>${e.score}<small>/10</small></b></div>
      <div><h4>${esc(e.verdict || "Feedback")}</h4><p style="margin:.3rem 0 0">${esc(e.feedback)}</p></div></div>
    ${(e.good?.length || e.missing?.length) ? `<div class="marks">
      ${e.good?.length ? `<div><h5>${e.estimated ? "You seem to cover" : "Good"}</h5><ul>${e.good.map((x) => `<li><span class="hl">${esc(x)}</span></li>`).join("")}</ul></div>` : ""}
      ${e.missing?.length ? `<div><h5>${e.estimated ? "Not mentioned" : "Missing"}</h5><ul>${e.missing.map((x) => `<li><span class="miss">${esc(x)}</span></li>`).join("")}</ul></div>` : ""}
    </div>` : ""}
    ${e.model_answer ? `<details class="model"><summary>How a strong candidate would answer</summary><p>${esc(e.model_answer)}</p></details>` : ""}
    ${e.estimated && q.answer ? `<div class="selfscore"><strong>Score yourself honestly</strong>
      ${(q.ideal || []).map((p, i) => `<label><input type="checkbox" class="sc-pt" ${e.good?.includes(p) ? "checked" : ""}> ${esc(p)}</label>`).join("")}
      <input type="range" min="0" max="10" value="${e.score}" id="sc-range" aria-label="Your score"><span class="small muted">Your score: <b id="sc-val">${e.score}</b>/10</span></div>` : ""}
  </div>`;
}

async function interview(id) {
  const s = await api(`/api/interviews/${id}`);
  if (s.status === "done") { location.hash = `#/report/${id}`; return; }
  drawRoom(s, null);
}

function drawRoom(s, justAnswered) {
  stopAll();
  const qs = s.questions;
  const cur = justAnswered ? qs.find((q) => q.id === justAnswered) : qs.find((q) => q.answer == null);
  if (!cur) { finishInterview(s.id); return; }
  const idx = qs.indexOf(cur);
  const nextQ = qs.find((q) => q.answer == null);
  const isAnswered = cur.answer != null;
  const mainCount = qs.filter((q) => q.kind !== "followup").length;
  const mainIdx = qs.slice(0, idx + 1).filter((q) => q.kind !== "followup").length;
  render(`
  <div class="room">
    <div class="room-main">
      <div class="ticks" aria-hidden="true">${qs.map((q, i) => `<i class="${q.kind === "followup" ? "fu " : ""}${i === idx ? "now" : q.answer != null ? "done" : ""}"></i>`).join("")}</div>
      <div class="q-meta"><span class="kind ${cur.kind === "followup" ? "followup" : ""}">${esc(cur.kind_label)}</span>
        <span>${cur.kind === "followup" ? "Digging deeper into your last answer" : `Question ${mainIdx} of ${mainCount}`}</span>
        <span class="mono">${esc((cur.repo || "").split("/").pop())}</span>
        <button class="btn ghost small" id="read" type="button" aria-label="Read the question aloud">${SPEAK} Read aloud</button></div>
      <p class="question" id="qtext">${esc(cur.text)}</p>
      ${isAnswered ? `<div class="muted small">Your answer</div><p style="white-space:pre-wrap;margin:.3rem 0 0">${esc(cur.answer || "(skipped)")}</p>${evalHTML(cur, s)}
        <div class="q-actions">${nextQ ? `<button class="btn" id="next">${nextQ.kind === "followup" ? "Answer the follow-up" : "Next question"}</button>` : `<button class="btn" id="finish">See my report</button>`}
        <a class="small" href="#/" style="margin-left:auto">Pause and continue later</a></div>`
      : `<div class="answer-box"><textarea id="ans" placeholder="Answer like you would out loud: what, how, why, and a real example from your code." aria-label="Your answer"></textarea>
          <div class="answer-tools"><button class="mic" id="mic" type="button" aria-label="Answer by voice">${MIC}</button><span class="small muted" id="mic-note">${("webkitSpeechRecognition" in window || "SpeechRecognition" in window) ? "Tap the mic and speak" : "Voice works in Chrome and Edge"}</span><span class="timer" id="timer">0:00</span></div></div>
        <div class="q-actions"><button class="btn" id="send">Submit answer</button><button class="btn ghost" id="skip">Skip</button>
        <a class="small" href="#/" style="margin-left:auto">Pause and continue later</a></div><div id="q-err"></div>`}
    </div>
    <aside class="side">
      <h3>${esc(s.round_label)}</h3>
      <p>${esc(s.repos.map((r) => r.split("/").pop()).join(", "))}</p>
      ${cur.why ? `<h3>This question tests</h3><p>${esc(cur.why)}</p>` : ""}
      <h3>Tips</h3><ul><li>Name the real file or function.</li><li>Say why, not only what.</li><li>Unsure? Say what you know and how you'd find out.</li></ul>
      ${s.note ? `<p class="small">${esc(s.note)}</p>` : ""}
    </aside>
  </div>`);
  $("#read").addEventListener("click", () => speak(cur.text));
  if (isAnswered) {
    $("#next")?.addEventListener("click", () => drawRoom(s, null));
    $("#finish")?.addEventListener("click", () => finishInterview(s.id));
    const range = $("#sc-range");
    if (range) {
      let t;
      const save = () => { clearTimeout(t); t = setTimeout(async () => { try { s = await api(`/api/interviews/${s.id}/self-score`, { method: "POST", body: { qid: cur.id, score: +range.value } }); } catch {} }, 350); };
      range.addEventListener("input", () => { $("#sc-val").textContent = range.value; save(); });
      $$(".sc-pt").forEach((c) => c.addEventListener("change", () => {
        const n = $$(".sc-pt").length, k = $$(".sc-pt:checked").length;
        range.value = Math.round((10 * k) / Math.max(n, 1)); $("#sc-val").textContent = range.value; save();
      }));
    }
    $("#eval").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "nearest" });
    return;
  }
  const t0 = Date.now();
  const timer = setInterval(() => { const el = $("#timer"); if (!el) return clearInterval(timer); const sec = Math.round((Date.now() - t0) / 1000); el.textContent = `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`; }, 1000);
  const ans = $("#ans");
  const draftKey = `draft-${s.id}-${cur.id}`;
  ans.value = sessionStorage.getItem(draftKey) || "";
  ans.addEventListener("input", () => sessionStorage.setItem(draftKey, ans.value));
  ans.focus();
  setupMic(ans, draftKey);
  const submit = async (skip) => {
    if (!skip && ans.value.trim().length < 3) { $("#q-err").innerHTML = errorBox("Say or type an answer first, or tap Skip."); return; }
    stopAll(); clearInterval(timer);
    $("#send").disabled = true; $("#skip").disabled = true;
    $("#q-err").innerHTML = `<div class="thinking"><i></i><i></i><i></i> ${STATUS.ai ? "The interviewer is checking your answer against your code…" : "Saving…"}</div>`;
    try {
      const ns = await api(`/api/interviews/${s.id}/${skip ? "skip" : "answer"}`, { method: "POST", body: skip ? { qid: cur.id } : { qid: cur.id, answer: ans.value, seconds: (Date.now() - t0) / 1000 } });
      sessionStorage.removeItem(draftKey);
      drawRoom(ns, cur.id);
    } catch (e) { $("#send").disabled = false; $("#skip").disabled = false; $("#q-err").innerHTML = errorBox(e); }
  };
  $("#send").addEventListener("click", () => submit(false));
  $("#skip").addEventListener("click", () => submit(true));
  ans.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) submit(false); });
}

function setupMic(ans, draftKey) {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const btn = $("#mic");
  if (!SR) { btn.disabled = true; return; }
  let on = false, base = "";
  btn.addEventListener("click", () => {
    if (on) { recog?.stop(); return; }
    recog = new SR();
    recog.lang = "en-IN"; recog.continuous = true; recog.interimResults = true;
    base = ans.value ? ans.value.replace(/\s*$/, " ") : "";
    let finals = "";
    recog.onresult = (ev) => {
      let interim = "";
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        const t = ev.results[i][0].transcript;
        if (ev.results[i].isFinal) finals += t.trim() + ". "; else interim += t;
      }
      ans.value = base + finals + interim;
      sessionStorage.setItem(draftKey, ans.value);
    };
    recog.onstart = () => { on = true; btn.classList.add("rec"); btn.setAttribute("aria-label", "Stop recording"); $("#mic-note").textContent = "Listening… tap again to stop"; };
    recog.onend = () => { on = false; btn.classList.remove("rec"); btn.setAttribute("aria-label", "Answer by voice"); const n = $("#mic-note"); if (n) n.textContent = "Tap the mic to add more"; };
    recog.onerror = (e) => { const n = $("#mic-note"); if (n) n.textContent = e.error === "not-allowed" ? "Allow the microphone in the browser's address bar" : `Mic error: ${e.error}`; };
    recog.start();
  });
}

async function finishInterview(id) {
  render(`<div class="working"><h2>Writing your report…</h2><div class="bar indet"><i></i></div><p class="muted">${STATUS.ai ? "The interviewer is going through all your answers." : "Adding up your scores."}</p></div>`);
  await api(`/api/interviews/${id}/finish`, { method: "POST" });
  location.hash = `#/report/${id}`;
}

/* ---------------- report ---------------- */
async function report(id) {
  let s = await api(`/api/interviews/${id}`);
  if (s.status !== "done") s = await api(`/api/interviews/${id}/finish`, { method: "POST" });
  const r = s.report || {};
  const vColor = /strong|^hire/i.test(r.verdict) ? "var(--pass)" : /lean hire/i.test(r.verdict) ? "var(--hi)" : "var(--red)";
  const dims = [["technical", "Technical"], ["communication", "Communication"], ["problem_solving", "Problem solving"], ["ownership", "Knows own code"]].filter(([k]) => r[k] != null);
  render(`
    <div class="sheet-head report-head"><h2>Interview <em>report</em></h2><div class="actions">
      <button class="btn ghost small" id="md">Copy as Markdown</button><button class="btn ghost small" onclick="print()">Print or save PDF</button>
      <a class="btn small" href="#/setup/${(s.review_ids || []).join(",")}">Practice again</a></div></div>
    <div class="report-top">${stamp("Overall", r.overall ?? 0, "out of 100")}
      <div><span class="verdict-tag" style="color:${vColor}">${esc(r.verdict || "")}</span><p style="margin:.2rem 0 0;font-size:var(--step-1)">${esc(r.summary || "")}</p>
      <p class="muted small" style="margin:.6rem 0 0">${esc(s.round_label)} on ${esc(s.repos.map((x) => x.split("/").pop()).join(", "))}. ${r.answered}/${r.total} answered in ${r.minutes} min.</p></div></div>
    ${dims.length ? `<div class="dims">${dims.map(([k, l]) => `<div><b style="color:${tone(r[k], 10)}">${r[k]}<small style="font-size:.8rem;color:var(--chalk-dim)">/10</small></b><span>${l}</span></div>`).join("")}</div>` : ""}
    <div class="two section">
      <div><div class="group-title"><h3>Strengths</h3></div><ul class="qlist">${(r.strengths || []).map((x) => `<li>${esc(x)}</li>`).join("") || "<li class='muted'>Answer more questions to see strengths.</li>"}</ul></div>
      <div><div class="group-title"><h3>Work on</h3></div><ul class="qlist">${(r.improve || []).map((x) => `<li>${esc(x)}</li>`).join("") || "<li class='muted'>Nothing major.</li>"}</ul></div>
    </div>
    ${r.study_plan?.length ? `<div class="section"><div class="group-title"><h3>Study plan for this week</h3></div><ol class="plan">${r.study_plan.map((p) => `<li><b>${esc(p.topic)}</b><span class="muted">${esc(p.why)}</span><br>Practice: ${esc(p.practice)}</li>`).join("")}</ol></div>` : ""}
    <div class="section"><div class="group-title"><h3>Every question</h3><span class="muted small">Tap to see your answer and a strong answer</span></div>
      ${s.questions.map((q) => { const e = q.eval || {}; return `<details class="qa"><summary><span class="sc" style="color:${e.score != null ? tone(e.score, 10) : "var(--chalk-dim)"}">${e.score ?? "–"}</span>
        <span><span class="kind ${q.kind === "followup" ? "followup" : ""}" style="font-size:.75rem">${esc(q.kind_label)}</span> ${esc(q.text)}</span></summary>
        <div class="inner"><p><strong>You:</strong> ${esc(q.answer == null ? "(not answered)" : q.answer || "(skipped)")}</p>${e.feedback ? `<p class="muted">${esc(e.feedback)}</p>` : ""}
        ${e.model_answer ? `<p style="border-left:2px solid var(--pass);padding-left:.8rem"><strong>Strong answer:</strong> ${esc(e.model_answer)}</p>` : ""}</div></details>`; }).join("")}
    </div>`);
  $("#md").addEventListener("click", async () => copy(await api(`/api/interviews/${id}/markdown`), "Report copied"));
}

/* ---------------- history ---------------- */
function trendChart(points) {
  if (points.length < 2) return "";
  const w = 640, h = 140, pad = 24;
  const xs = (i) => pad + (i / (points.length - 1)) * (w - 2 * pad), ys = (v) => h - pad - (v / 100) * (h - 2 * pad);
  const d = points.map((p, i) => `${xs(i)},${ys(p.overall)}`).join(" ");
  return `<svg class="trend" viewBox="0 0 ${w} ${h}" role="img" aria-label="Interview scores over time">
    ${[0, 50, 100].map((v) => `<line x1="${pad}" x2="${w - pad}" y1="${ys(v)}" y2="${ys(v)}" stroke="var(--rule)"/><text x="0" y="${ys(v) + 4}" fill="var(--muted)" font-size="11">${v}</text>`).join("")}
    <polyline points="${d}" fill="none" stroke="var(--red)" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>
    ${points.map((p, i) => `<circle cx="${xs(i)}" cy="${ys(p.overall)}" r="5" fill="var(--red)"><title>${p.overall}/100</title></circle>`).join("")}</svg>`;
}
async function history() {
  const [reviews, sessions] = await Promise.all([api("/api/reviews"), api("/api/interviews")]);
  const done = sessions.filter((s) => s.status === "done" && s.overall != null).reverse();
  render(`<p class="kicker">Progress</p><h2 style="margin-top:.8rem">My <em>progress.</em></h2>
    <div class="history-paper"><div class="section-head"><h3>Interview scores</h3></div>
      ${done.length > 1 ? trendChart(done) : `<p class="muted">Finish two interviews to see your trend.</p>`}
      ${sessions.length ? `<ul class="rows">${sessions.map(sessionRow).join("")}</ul>` : ""}</div>
    <div class="history-paper"><div class="section-head"><h3>Repo scores</h3><span class="muted small">Review again after fixing to see the line go up</span></div>
      ${reviews.length ? `<ul class="rows">${reviews.map((r) => `<li><div class="score-chip" style="color:${tone(r.score)}">${r.score}<small>${gradeOf(r.score)}</small></div>
        <div><a class="name" href="#/review/${r.id}">${esc(r.repo)}</a><div class="sub">${r.history.map((h) => h.score).join(" → ")}</div></div><div>${spark(r.history)}</div></li>`).join("")}</ul>`
      : `<div class="empty">No reviews yet. <a href="#/">Review your first repo</a>.</div>`}</div>`);
}

/* ---------------- boot ---------------- */
(async () => {
  try { STATUS = await api("/api/status"); } catch {}
  const pill = $("#ai-pill");
  pill.textContent = STATUS.ai ? `AI on (${STATUS.providers.join(" + ")})` : "AI off: static review";
  pill.classList.toggle("on", !!STATUS.ai);
  route();
})();
