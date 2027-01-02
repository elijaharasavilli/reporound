/* RepoRound 1.4: the fix plan by time, simple words in four languages, the comparison with a friend, the before and after card.
   Uses the small helpers of app.js ($, esc, api, render, toast). */
"use strict";

const NATIVE = { English: "English", Telugu: "తెలుగు", Hindi: "हिन्दी", Tamil: "தமிழ்" };
const VOICE = { English: "en-IN", Telugu: "te-IN", Hindi: "hi-IN", Tamil: "ta-IN" };
const remember = (key, value) => { try { if (value) localStorage.setItem(key, value); return localStorage.getItem(key); } catch { return value || null; } };
let wordsIn = null; // the chosen language, also when the browser forgets
const simpleLang = () => wordsIn || (NATIVE[remember("rr-simple")] ? remember("rr-simple") : "English");
const timeWords = (m) => (m < 60 ? `${m} min` : m === 60 ? "1 hour" : `${m / 60} hours`);

/* ---------------- fix plan by time ---------------- */
function simpleHTML(plan, n) {
  const s = plan?.steps.find((x) => x.n === n);
  if (!s?.simple) return "";
  const speak = window.speechSynthesis ? `<button type="button" class="speak" data-say="${n}" aria-label="Read this aloud">Listen</button>` : "";
  return `<div class="simple" lang="${VOICE[simpleLang()]}"><p>${esc(s.simple)}</p>${speak}</div>`;
}

/* The same number as in the plan, so one repair never shows two different values. */
function pointsOf(plan, n, f) {
  const s = plan?.steps.find((x) => x.n === n);
  return s ? (s.points ? `+${s.points} pts` : "small") : `+${+f.cost.toFixed(1)} pts`;
}

function planHTML(plan) {
  if (!plan?.steps.length) return "";
  const langs = Object.entries(NATIVE).map(([k, v]) => `<option value="${k}" ${k === simpleLang() ? "selected" : ""}>${v}</option>`).join("");
  return `<section class="plan-time" aria-label="Fix plan by time">
    <div class="group-title"><h3>How much time do you have?</h3><label class="words-in">Explain in <select id="words-in" aria-label="Language of the simple words">${langs}</select></label></div>
    ${plan.alert ? `<div class="alert">${esc(plan.alert)}</div>` : ""}
    <div class="plan-pick"><div class="seg" role="group" aria-label="Time">${plan.budgets.map((b, i) =>
      `<button type="button" data-plan="${i}" aria-pressed="${i === 1}">${timeWords(b.budget)}</button>`).join("")}</div>
      <p class="plan-score" id="plan-score" aria-live="polite"></p></div>
    <ol class="plan-steps" id="plan-steps"></ol>
    <p class="muted small">Minutes are a guess for doing it by hand. The points are counted with the same rules as your score.</p></section>`;
}

function showPlan(plan, i) {
  const b = plan.budgets[i], by = Object.fromEntries(plan.steps.map((s) => [s.n, s]));
  $("#plan-score").innerHTML = `${plan.score} <span aria-label="to">→</span> <b>${b.score}</b>`;
  $("#plan-steps").innerHTML = b.steps.map((n) => `<li><a href="#f-${n}" data-step="${n}">${esc(by[n].title)}</a>
    <span>${by[n].minutes} min${by[n].points ? `, +${by[n].points}` : ""}</span></li>`).join("") || `<li class="none">Every repair here needs more time. Choose a longer one.</li>`;
  $$("[data-plan]").forEach((x) => x.setAttribute("aria-pressed", +x.dataset.plan === i));
}

function say(text, lang) {
  speechSynthesis.cancel();
  const voice = speechSynthesis.getVoices().find((v) => v.lang.replace("_", "-").startsWith(VOICE[lang].slice(0, 2)));
  if (!voice) { toast(`This device has no ${lang} voice. You can add one in its settings.`); return; }
  const u = new SpeechSynthesisUtterance(text);
  u.voice = voice; u.lang = voice.lang; u.rate = .95;
  speechSynthesis.speak(u);
}

function planEvents(id, plan) {
  if (!plan?.steps.length) return;
  showPlan(plan, 1);
  $$("[data-plan]").forEach((b) => b.addEventListener("click", () => showPlan(plan, +b.dataset.plan)));
  $("#plan-steps").addEventListener("click", (ev) => {
    const a = ev.target.closest("[data-step]");
    if (!a) return;
    ev.preventDefault(); // the address after # belongs to the pages
    const item = $(`#f-${a.dataset.step}`), box = $("details", item);
    box.open = true;
    item.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" });
    $("summary", box).focus({ preventScroll: true });
  });
  $("#words-in").addEventListener("change", async (ev) => {
    wordsIn = ev.target.value; remember("rr-simple", wordsIn);
    const at = window.scrollY;
    await reviewPage(id);
    window.scrollTo(0, at);
  });
  $$("[data-say]").forEach((b) => b.addEventListener("click", () => say(plan.steps.find((s) => s.n === +b.dataset.say).simple, simpleLang())));
}

/* ---------------- with a friend ---------------- */
async function friendPage(jobId) {
  if (jobId) return friendResult(await api(`/api/jobs/${jobId}`));
  render(`<div class="page-head"><p class="kicker">With a friend</p><h2 style="margin-top:.8rem">Learn from <em>each other.</em></h2>
    <p class="lede">Put two GitHub names side by side, or two repos. You see what your friend already does, what you can show in return, and where to start.</p></div>
    <form class="setup friend-form" id="friend-form" autocomplete="off">
      <label class="field">You<input type="text" id="f-you" required placeholder="your-name" value="${esc(remember("rr-me") || "")}"></label>
      <label class="field">Your friend<input type="text" id="f-friend" required placeholder="friends-name"></label>
      <p class="muted small">Only public repos are read. Ask your friend first, it is more fun together. ${STATUS.public ? "Online, the 4 newest repos of each are read." : "The 8 newest repos of each are read."}</p>
      <div><button class="btn" id="f-go">Compare</button></div><div id="f-err"></div></form>`);
  $("#friend-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const go = $("#f-go"); go.disabled = true;
    try {
      const j = await api("/api/friend", { method: "POST", body: { you: $("#f-you").value.trim(), friend: $("#f-friend").value.trim(), language: simpleLang() } });
      if (!$("#f-you").value.includes("/")) remember("rr-me", $("#f-you").value.trim());
      sessionStorage.setItem("job-mode-" + j.job, "friend");
      location.hash = `#/job/${j.job}`;
    } catch (e) { go.disabled = false; $("#f-err").innerHTML = errorBox(e); }
  });
}

function friendResult(j) {
  const c = j.friend;
  if (!c) { location.hash = "#/friend"; return; }
  const last = (repo) => esc(repo.split("/").pop());
  const side = (s, who) => `<div class="fside"><p class="kicker">${who}</p><h3>${esc(s.name.split("/").pop())}</h3><div class="fscore" style="color:${tone(s.score)}">${s.score}</div>
    <p class="muted small">${s.repos > 1 ? `average of ${s.repos} repos, best: <a href="#/review/${s.best.id}">${last(s.best.repo)}</a> (${s.best.score})` : `<a href="#/review/${s.best.id}">Open the review</a>`}<br>${s.tests} tests</p></div>`;
  const pct = (x) => (x == null ? "n/a" : `${x}%`);
  const rate = (x) => (c.you.repos > 1 || c.friend.repos > 1 ? `<span class="muted small">you ${x.you}%, friend ${x.friend}% of the repos</span>` : "");
  render(`<p class="kicker">With a friend</p><h2 style="margin-top:.8rem">Side by <em>side.</em></h2>
    <div class="fsides">${side(c.you, "You")}${side(c.friend, "Your friend")}</div>
    <div class="history-paper"><table class="ftable"><thead><tr><th>What was checked</th><th>You</th><th>Friend</th></tr></thead><tbody>
      ${c.categories.map((x) => `<tr><td>${esc(x.name)}</td><td class="${x.you > x.friend ? "more" : ""}">${pct(x.you)}</td><td class="${x.friend > x.you ? "more" : ""}">${pct(x.friend)}</td></tr>`).join("")}</tbody></table></div>
    ${c.learn.length ? `<div class="group-title"><h3>Take these over from your friend</h3></div><ol class="flearn">${c.learn.map((x) => `<li><strong>${esc(x.habit)}</strong> ${rate(x)}
      <p>${esc(x.simple)}</p>${x.start.repo ? `<a href="#/review/${x.start.review}">Start with ${last(x.start.repo)}, about ${x.start.minutes} min</a>` : ""}</li>`).join("")}</ol>` : `<div class="group-title"><h3>Your friend has nothing that you miss</h3></div>`}
    ${c.teach.length ? `<div class="group-title"><h3>You can show your friend</h3></div><ul class="qlist">${c.teach.map((x) => `<li><strong>${esc(x.habit)}</strong> ${rate(x)}</li>`).join("")}</ul>` : ""}
    ${c.together.length ? `<div class="group-title"><h3>You both miss this, do it together</h3></div><ul class="qlist">${c.together.map((x) => `<li><strong>${esc(x.habit)}</strong></li>`).join("")}</ul>` : ""}
    ${j.left_out?.length ? `<p class="muted small">Could not be read: ${j.left_out.map(last).join(", ")}</p>` : ""}
    <p style="margin-top:2.4rem"><a class="btn ghost small" href="#/friend">Compare again</a></p>`);
}

/* ---------------- before and after: a tall card for LinkedIn and Instagram ---------------- */
const INK = "#1B1A17", PEN = "#C8321E";
function roundStamp(g, x, y, r, score, color, tilt) {
  g.save(); g.translate(x, y); g.rotate(tilt);
  g.strokeStyle = g.fillStyle = color; g.textAlign = "center";
  g.lineWidth = r / 15; g.beginPath(); g.arc(0, 0, r, 0, Math.PI * 2); g.stroke();
  g.lineWidth = r / 50; g.beginPath(); g.arc(0, 0, r * .87, 0, Math.PI * 2); g.stroke();
  g.font = `700 ${Math.round(r * .95)}px Fraunces, Georgia, serif`; g.fillText(String(score), 0, r * .33);
  g.restore();
}
function fitText(g, text, width) {
  let s = text;
  while (g.measureText(s).width > width && s.length > 4) s = s.slice(0, -2);
  return s === text ? s : `${s.trimEnd()}…`;
}
function drawCard(c) {
  const W = 1080, H = 1350, cv = document.createElement("canvas");
  cv.width = W; cv.height = H;
  const g = cv.getContext("2d"), name = c.repo.split("/").pop();
  g.fillStyle = "#EFE8D8"; g.fillRect(0, 0, W, H);
  g.save(); g.shadowColor = "rgba(70,45,10,.35)"; g.shadowBlur = 50; g.shadowOffsetY = 20; g.fillStyle = "#FFFDF8"; g.fillRect(60, 60, W - 120, H - 120); g.restore();
  g.strokeStyle = "#EFE6D4"; g.lineWidth = 1;
  for (let y = 120; y < H - 60; y += 46) { g.beginPath(); g.moveTo(60, y); g.lineTo(W - 60, y); g.stroke(); }
  g.strokeStyle = "#E7A597"; g.lineWidth = 2; g.beginPath(); g.moveTo(130, 60); g.lineTo(130, H - 60); g.stroke();
  let size = 96; g.fillStyle = INK;
  do { g.font = `600 ${size}px Fraunces, Georgia, serif`; size -= 4; } while (g.measureText(name).width > W - 300 && size > 40);
  g.fillText(name, 170, 210);
  roundStamp(g, 330, 440, 130, c.from_score, "#8A8272", -.1);
  roundStamp(g, 740, 430, 180, c.to_score, PEN, -.14);
  g.strokeStyle = PEN; g.lineWidth = 9; g.lineCap = "round"; g.lineJoin = "round"; // a pen arrow from the old score to the new one
  g.beginPath(); g.moveTo(475, 470); g.quadraticCurveTo(510, 490, 542, 462); g.stroke();
  g.beginPath(); g.moveTo(518, 448); g.lineTo(544, 460); g.lineTo(532, 488); g.stroke();
  g.fillStyle = "#6B655A"; g.font = "500 28px Inter, sans-serif"; g.textAlign = "center";
  g.fillText("before", 330, 620); g.fillText(c.days > 0 ? `${c.days} ${c.days === 1 ? "day" : "days"} later` : "the same day", 740, 660);
  g.textAlign = "left"; g.fillStyle = INK; g.font = "600 44px Fraunces, Georgia, serif";
  g.fillText("What is better now", 170, 770);
  c.proud.slice(0, 5).forEach((good, i) => {
    const y = 850 + i * 66;
    g.strokeStyle = "#2F6B4F"; g.lineWidth = 6; g.beginPath(); g.moveTo(172, y - 12); g.lineTo(184, y); g.lineTo(206, y - 28); g.stroke();
    g.fillStyle = "#3A372F"; g.font = "500 30px Inter, sans-serif"; g.fillText(fitText(g, good, W - 340), 232, y);
  });
  if (c.proud.length > 5) { g.fillStyle = PEN; g.font = "700 42px Caveat, cursive"; g.fillText(`and ${c.proud.length - 5} more`, 232, 850 + 5 * 66); }
  g.fillStyle = "#8A8272"; g.font = "500 22px Inter, sans-serif";
  g.fillText(c.new_rules ? `Measured with RepoRound ${c.versions[0]}, then ${c.versions[1]} (new rules)` : `Measured with RepoRound ${c.versions[1]}`, 170, H - 96);
  return cv;
}
async function beforeAfterCard(c) {
  await Promise.all(["600 40px Fraunces", "700 40px Fraunces", "500 28px Inter", "700 40px Caveat"].map((f) => document.fonts.load(f)));
  const a = document.createElement("a");
  a.download = `reporound-${c.repo.split("/").pop()}-${c.from_score}-to-${c.to_score}.png`;
  a.href = drawCard(c).toDataURL("image/png");
  a.click();
  toast("Card saved. Tell people what was hard to repair, that is the interesting part.");
}
