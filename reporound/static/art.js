// RepoRound: the red pen drawings (logo, pen, stamp, hero paper, home story) and the share card.
// Loaded before app.js; uses esc() and STATUS from app.js only when a page is drawn.
"use strict";
const PEN_SVG = `<svg class="pen" viewBox="0 0 620 120" aria-hidden="true"><rect x="120" y="38" width="440" height="44" rx="22" fill="#1B1A17"/><rect x="120" y="38" width="440" height="12" rx="6" fill="#3A372F"/><rect x="420" y="36" width="16" height="48" rx="3" fill="#B98A3E"/><rect x="452" y="30" width="96" height="10" rx="5" fill="#B98A3E"/><path d="M120 44 L 60 56 L 22 60 L 60 64 L 120 76 Z" fill="#C9A15A"/><path d="M22 60 L 100 60" stroke="#7A5A22" stroke-width="2"/><circle cx="22" cy="60" r="3" fill="#C8321E"/></svg>`;
const CIRCLE_PATH = "M30 6 C 140 -2, 360 0, 398 14 C 420 26, 380 42, 220 42 C 90 42, 8 38, 10 22 C 12 10, 40 4, 70 5";
const LOGO = `<svg viewBox="0 0 34 34" aria-hidden="true"><path d="M17 3c8 0 14 6 14 14s-6 14-14 14S3 25 3 17 9 3 17 3z" fill="none" stroke="#C8321E" stroke-width="2.4"/><path d="M10 17.5l5 5 9.5-11" fill="none" stroke="#1B1A17" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
const stamp = (label, score, sub, cls = "") => `<div class="stamp-big ${cls}" role="img" aria-label="${esc(label)} ${score}, ${esc(sub)}"><span>${esc(label)}</span><b>${score}</b><span>${esc(sub)}</span></div>`;

function heroArt() {
  const L = (n, html) => `<div class="code-line"><span class="ln">${n}</span>${html}</div>`;
  return `<div class="hero-art" aria-label="Example: a page of code marked up by RepoRound">
    <div class="sheet-back" aria-hidden="true"></div>
    <div class="sheet-front">
      <div class="sheet-head"><span>bunny-worker / src / index.ts</span><span>Reviewer: RepoRound</span></div>
      ${L(24, `<span class="kw">let</span> keyCache = <span class="kw">null</span>;`)}
      ${L(25, `<span class="kw">async function</span> googleKeys() {`)}
      ${L(26, `  <span class="kw">if</span> (keyCache) <span class="kw">return</span> keyCache.keys;`)}
      ${L(27, `  <span class="kw">const</span> res = <span class="kw">await</span> fetch(JWKS_URL);`)}
      <div class="code-line"><span class="ln">28</span>  <span class="kw">const</span> { keys } = <span class="kw">await</span> res.json();<svg class="circle-pen" viewBox="0 0 420 48" preserveAspectRatio="none" aria-hidden="true"><path class="draw" d="${CIRCLE_PATH}" fill="none" stroke="#C8321E" stroke-width="2.8" stroke-linecap="round" vector-effect="non-scaling-stroke"/></svg></div>
      ${L(29, `  keyCache = { keys, until };`)}
      ${L(30, `  <span class="kw">return</span> keys;`)}
      ${L(31, `}`)}
      ${L(32, ``)}
      ${L(33, `<span class="kw">async function</span> isAdmin(uid, token) {`)}
      ${L(34, `  <span class="cm">// uid comes from the signed token</span>`)}
      <div class="margin-note"><svg viewBox="0 0 54 70" aria-hidden="true"><path class="draw" d="M44 4 C 20 10, 8 30, 14 60 M14 60 L 6 50 M14 60 L 24 52" fill="none" stroke="#C8321E" stroke-width="2.6" stroke-linecap="round"/></svg>
        <p>res.ok is never checked. One bad answer is cached for an hour.</p></div>
    </div>
    ${PEN_SVG}
    ${stamp("Reviewed", 100, "Grade A", "stampdrop")}
  </div>`;
}

function storySections() {
  const L = (n, html) => `<div class="code-line"><span class="ln">${n}</span>${html}</div>`;
  return `
  <section class="story dark" id="how">
    <div class="reveal"><p class="kicker">01 · The red pen</p><h2>Every line read. Every problem <em>circled.</em></h2>
      <p class="lede">Leaked keys, missing tests, functions too long to follow, a README a recruiter would skip. Each one points at the exact file and line, sorted by how many points it costs you.</p>
      <ul class="tally">${[["Security", 25], ["Testing and CI", 20], ["Code quality", 20], ["Documentation", 15], ["Project hygiene", 10], ["Recruiter appeal", 10]].map(([k, v]) => `<li><span>${k}</span><b>${v} pts</b></li>`).join("")}</ul></div>
    <div class="page-card reveal" aria-label="Example: a Python file with three problems marked">
      <div class="sheet-head"><span>bot / main.py</span></div>
      <div class="code-line"><span class="ln">3</span>API_KEY = <span class="str">"sk_live_8f2a…"</span><svg class="u-line" viewBox="0 0 250 20" preserveAspectRatio="none" aria-hidden="true"><path class="draw" d="M2 10 C 60 4, 160 16, 248 8" fill="none" stroke="#C8321E" stroke-width="3" stroke-linecap="round" vector-effect="non-scaling-stroke"/></svg></div>
      ${L(4, "")}
      <div class="code-line"><span class="ln">5</span><span class="kw">def</span> handle_update(update):<svg class="brace" viewBox="0 0 40 150" preserveAspectRatio="none" aria-hidden="true"><path class="draw" d="M30 4 C 10 10, 10 60, 18 75 C 10 90, 10 140, 30 146" fill="none" stroke="#C8321E" stroke-width="2.6" stroke-linecap="round" vector-effect="non-scaling-stroke"/></svg></div>
      ${L(6, "    city = update.text.split()[1]")}
      ${L(7, "    r = requests.get(URL + city)")}
      ${L(8, `    <span class="kw">return</span> r.json()[<span class="str">"temp"</span>]`)}
      <div class="notes"><p>Line 3: a live key in a public repo. Revoke it today.</p><p>Lines 5 to 96: one function, four jobs. Split it.</p><p>Line 7: no timeout. One slow API and the bot hangs.</p></div>
      ${stamp("Score", 61, "Grade C", "stampdrop")}
    </div>
  </section>
  <section class="story">
    <div class="reveal" style="grid-column:1 / -1;max-width:900px"><p class="kicker">02 · A second look</p><h2>AI finds more. Then we <em>check</em> what it says.</h2>
      <p class="lede">An AI reviewer looks for what rules can't: missing timeouts, weak error handling, design problems. A second pass reads the real lines behind every claim, so nothing made up reaches you.</p></div>
    <div class="claims reveal">
      <div class="claim"><p class="kicker" style="color:var(--faint)">AI claim · bot/main.py</p><p class="t">No timeout on the weather API call.</p><p class="c">58  r = requests.get(URL + city)</p><span class="stamp-box ok">Checked · line 58</span></div>
      <div class="claim"><p class="kicker" style="color:var(--faint)">AI claim · bot/storage.py</p><p class="t struck">SQLite writes have no locking.</p><p class="hand" style="font-size:1.6rem;margin:.6rem 0 0">This file writes JSON to a temp file and swaps it in. There is no SQLite here.</p><span class="stamp-box no">Removed · not true</span></div>
    </div>
  </section>
  <section class="story tan">
    <div class="reveal"><p class="kicker">03 · The interview</p><h2>Then it asks about <em>your</em> files.</h2>
      <p class="lede">Six rounds, from a project deep dive to a client call. Answer by voice or text. Vague answers get a follow up. Every answer gets a score out of 10 and a model answer, in English or seven Indian languages.</p></div>
    <div class="fan reveal" aria-label="Example interview question and score">
      <div class="qcard back" aria-hidden="true"><p class="k">Q1 · Project deep dive</p><p>Why does googleKeys() cache the keys, and for how long?</p></div>
      <div class="qcard front"><p class="k">Q2 · Scale it 10x</p><p>Two tabs send Bunny a message at the same moment. How many get through?</p>
        <div class="microw"><span class="micdot">${MIC}</span>Tap to answer by voice</div></div>
      <div class="answer-card"><div style="display:flex;justify-content:space-between;align-items:baseline"><span class="kicker" style="color:var(--faint)">Your answer</span><span class="sc">7<small>/10</small></span></div>
        <p class="hand" style="font-size:1.45rem;margin:.4rem 0 0">Good: you named the KV read and write. Missing: they are not atomic.</p></div>
    </div>
  </section>
  <section class="story flip" id="claude">
    <div class="reveal"><p class="kicker">04 · Inside Claude</p><h2>Say <em>make it 100.</em> Watch it happen.</h2>
      <p class="lede">RepoRound is also an MCP server. In Claude, Claude Code or Cursor, the AI reviews your repo, fixes each item, and reviews again to prove the score went up. No AI key needed: your assistant is the AI.</p>
      <span class="pipline">pip install -e ".[mcp]"</span></div>
    <div class="terminal reveal" aria-label="Example: Claude fixing a repo with RepoRound">
      <div class="dots" aria-hidden="true"><i></i><i></i><i></i></div>
      <p class="you">&gt; Make pathfinder-students score 100 on RepoRound.</p>
      <p style="margin-top:1rem"><span class="tool">reporound.review_repo</span>  pathfinder-students</p>
      <p style="padding-left:1.2rem">65 / C  ·  9 fixes, 1 marked high</p>
      <p class="dim" style="margin-top:.8rem">Deleting 43 unused UI files · adding LICENSE · fixing the key cache…</p>
      <p style="margin-top:.8rem"><span class="tool">reporound.review_repo</span>  pathfinder-students</p>
      <p style="padding-left:1.2rem;display:flex;align-items:center"><span class="big">100</span>Grade A · 0 to fix · +35</p>
    </div>
  </section>
  <section class="cta">
    <h2>Hand in your repo.</h2>
    <p>Get the red pen, the score and the interview in about a minute.</p>
    <a class="btn" href="#top" id="to-top">Review my repo</a>
    <div class="foot"><span>RepoRound ${esc(STATUS.version || "")} · made by Elijah Arasavilli</span>
      <span><a href="https://github.com/elijaharasavilli/reporound" target="_blank" rel="noopener">GitHub</a><a href="https://github.com/elijaharasavilli/reporound#use-it-inside-claude-mcp" target="_blank" rel="noopener">MCP setup</a></span></div>
  </section>`;
}


function miniTrend(scores) {
  if (scores.length < 2) return `<p class="small muted" style="margin:.6rem 0 0">Review it again after fixing to see your line go up.</p>`;
  const pts = scores.slice(-8), w = 292, h = 130, pad = 22;
  const x = (i) => pad + (i / (pts.length - 1)) * (w - 2 * pad), y = (v) => h - pad - (v / 100) * (h - 2 * pad);
  return `<svg class="trend-mini" viewBox="0 0 ${w} ${h}" role="img" aria-label="Score over time: ${pts.join(", ")}">
    ${[0, 50, 100].map((v) => `<line x1="${pad}" x2="${w - pad}" y1="${y(v)}" y2="${y(v)}" stroke="#EFE6D4"/>`).join("")}
    <polyline points="${pts.map((v, i) => `${x(i)},${y(v)}`).join(" ")}" fill="none" stroke="#C8321E" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>
    ${pts.map((v, i) => `<circle cx="${x(i)}" cy="${y(v)}" r="${i === pts.length - 1 ? 6 : 4}" fill="#C8321E"/><text x="${x(i)}" y="${y(v) - 11}" text-anchor="middle" font-family="Caveat, cursive" font-size="${i === pts.length - 1 ? 22 : 18}" font-weight="700" fill="${i === pts.length - 1 ? "#C8321E" : "#8A8272"}">${v}</text>`).join("")}</svg>`;
}

/* A share card for LinkedIn: drawn on a canvas with the page's own fonts, saved as a PNG. */
async function shareCard(d) {
  await document.fonts.ready;
  const W = 1200, H = 630, c = document.createElement("canvas");
  c.width = W; c.height = H;
  const g = c.getContext("2d");
  g.fillStyle = "#EFE8D8"; g.fillRect(0, 0, W, H);
  g.save(); g.translate(70, 60); g.rotate(-0.012);
  g.shadowColor = "rgba(70,45,10,.35)"; g.shadowBlur = 40; g.shadowOffsetY = 18;
  g.fillStyle = "#FFFDF8"; g.fillRect(0, 0, 1060, 510); g.shadowColor = "transparent";
  g.strokeStyle = "#EFE6D4"; g.lineWidth = 1;
  for (let yy = 40; yy < 510; yy += 40) { g.beginPath(); g.moveTo(0, yy); g.lineTo(1060, yy); g.stroke(); }
  g.strokeStyle = "#E7A597"; g.lineWidth = 2; g.beginPath(); g.moveTo(70, 0); g.lineTo(70, 510); g.stroke();
  g.fillStyle = "#8A8272"; g.font = "500 18px 'JetBrains Mono', monospace";
  g.fillText("REVIEWED BY REPOROUND", 110, 70);
  const name = d.repo.replace(/^local\//, "").split("/").pop();
  let size = 92; g.fillStyle = "#1B1A17";
  do { g.font = `600 ${size}px Fraunces, Georgia, serif`; size -= 4; } while (g.measureText(name).width > 620 && size > 40);
  g.fillText(name, 110, 175);
  g.font = "500 22px Inter, sans-serif"; g.fillStyle = "#4A463E";
  g.fillText(d.repo.startsWith("local/") ? "" : d.repo, 112, 215);
  const cats = Object.entries(d.categories).filter(([, v]) => !v.skipped);
  cats.forEach(([k, v], i) => {
    const cx = 112 + (i % 3) * 210, cy = 300 + Math.floor(i / 3) * 95;
    g.font = "400 18px Inter, sans-serif"; g.fillStyle = "#6B655A"; g.fillText(k, cx, cy);
    g.font = "700 38px Caveat, cursive"; g.fillStyle = v.score / v.max < .7 ? "#C8321E" : "#1B1A17";
    g.fillText(`${+v.score.toFixed(1)} / ${v.max}`, cx, cy + 40);
  });
  g.restore();
  g.save(); g.translate(930, 300); g.rotate(-0.2);
  g.strokeStyle = "#C8321E"; g.fillStyle = "rgba(255,248,239,.9)";
  g.lineWidth = 9; g.beginPath(); g.arc(0, 0, 150, 0, Math.PI * 2); g.fill(); g.stroke();
  g.lineWidth = 3; g.beginPath(); g.arc(0, 0, 130, 0, Math.PI * 2); g.stroke();
  g.fillStyle = "#C8321E"; g.textAlign = "center";
  g.font = "500 18px 'JetBrains Mono', monospace"; g.fillText("S C O R E", 0, -70);
  g.font = "700 140px Fraunces, Georgia, serif"; g.fillText(String(d.score), 0, 45);
  g.font = "500 20px 'JetBrains Mono', monospace"; g.fillText(`G R A D E  ${d.grade}`, 0, 95);
  g.restore();
  const a = document.createElement("a");
  a.download = `reporound-${name}-${d.score}.png`;
  a.href = c.toDataURL("image/png");
  a.click();
  toast("Share card saved. Post it on LinkedIn with a line about what you fixed.");
}
