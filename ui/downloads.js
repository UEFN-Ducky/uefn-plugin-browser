"use strict";
/* The Browser's own list of downloads, and the ring in the toolbar while one runs. The app says
   how far each is (browser_pane_download) and does what the list's buttons ask. */

(() => {
  /** The toolbar's button stays this long after the last one ended. */
  const KEEP_MS = 60 * 1000;
  const ROUND = 2 * Math.PI * 9; // the ring's length

  const style = document.createElement("style");
  style.textContent = `
#downloads svg { overflow: visible; }
#downloads .dl-back { stroke: var(--border-light); }
#downloads .dl-ring { stroke: var(--accent); transform: rotate(-90deg); transform-origin: 12px 12px; transition: stroke-dashoffset 0.25s linear; }
#downloads.is-unknown .dl-ring { animation: dl-turn 1.1s linear infinite; }
#downloads.is-done .dl-ring { stroke: var(--green); }
@keyframes dl-turn { from { transform: rotate(-90deg); } to { transform: rotate(270deg); } }
.dl-list { width: 320px; padding: 6px; background: var(--dropdown-bg); border: 1px solid var(--border); border-radius: var(--radius);
  box-shadow: var(--shadow-dropdown); color: var(--fg); font-size: 12px; outline: none; }
.dl-list h3 { margin: 0; padding: 4px 6px 6px; font-size: 12px; font-weight: 600; }
.dl-list p { margin: 0; color: var(--fg-dim); overflow-wrap: anywhere; }
.dl-list p:empty { display: none; }
.dl-list > p { padding: 4px 6px 8px; }
.dl-row { display: flex; flex-direction: column; gap: 4px; padding: 8px 6px; border-top: 1px solid var(--border-subtle); }
.dl-row strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 600; }
.dl-row .dl-program { color: var(--warn); }
.dl-row .dl-problem { color: var(--red); }
.dl-bar { height: 3px; border-radius: 2px; background: var(--border-light); overflow: hidden; }
.dl-bar[hidden] { display: none; }
.dl-bar span { display: block; height: 100%; background: var(--accent); }
.dl-buttons { display: flex; flex-wrap: wrap; gap: 6px; }
.dl-buttons:empty { display: none; }
.dl-buttons .notice-btn { padding: 3px 9px; font-size: 11px; }
@media (prefers-reduced-motion: reduce) { #downloads.is-unknown .dl-ring { animation: none; } #downloads .dl-ring { transition: none; } }
`;
  document.head.append(style);

  const files = new Map(); // id -> the app's newest words about it, and `problem`: what a button couldn't do
  let list = null;         // the open list: { box, rows: id -> its element's parts, empty, said }
  let endedAt = -Infinity;
  let endTimer = 0;

  /* ── The button ── */

  const button = document.createElement("button");
  button.id = "downloads";
  button.type = "button";
  button.hidden = true;
  button.style.display = "none"; // the toolbar's own style shows a hidden button
  button.setAttribute("aria-haspopup", "dialog");
  button.setAttribute("aria-expanded", "false");
  button.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">'
    + '<circle class="dl-back" cx="12" cy="12" r="9"/>'
    + `<circle class="dl-ring" cx="12" cy="12" r="9" stroke-dasharray="${ROUND}"/>`
    + '<path d="M12 7.5v8M8.8 12.6l3.2 3.2 3.2-3.2" stroke="currentColor" stroke-width="2"/></svg>';
  button.addEventListener("click", open);
  els.menu.before(button);

  function running() {
    return [...files.values()].filter((f) => f.state === "running");
  }

  /** 0 to 1 over all that run, or null when no site said how large its file is. */
  function progress(now) {
    if (!now.length) return 1;
    const known = now.filter((f) => f.total > 0);
    if (!known.length) return null;
    const sum = (key) => known.reduce((n, f) => n + f[key], 0);
    return Math.min(1, sum("bytes") / sum("total"));
  }

  function paintButton() {
    const now = running();
    const shown = now.length > 0 || !!list || Date.now() - endedAt < KEEP_MS;
    button.hidden = !shown;
    button.style.display = shown ? "" : "none";
    const part = progress(now);
    button.classList.toggle("is-unknown", part === null);
    button.classList.toggle("is-done", !now.length);
    button.querySelector(".dl-ring").style.strokeDashoffset = String(ROUND * (1 - (part === null ? 0.25 : part)));
    const words = !now.length ? "Downloads" : part === null ? "Downloading…" : `Downloading, ${Math.round(part * 100)} %`;
    button.title = words;
    button.setAttribute("aria-label", words);
  }

  /* ── What the app says ── */

  function keep(event) {
    const had = files.get(event.id) || {};
    files.set(event.id, {
      id: event.id,
      sub: event.pane_id ? subOf(event.pane_id) : had.sub || "",
      name: String(event.name || had.name || "File"),
      bytes: Math.max(0, Number(event.bytes) || 0),
      total: Math.max(0, Number(event.total) || 0),
      state: String(event.state),
      why: String(event.why || ""),
      resume: event.resume === true,
      program: !!event.program,
      problem: "",
    });
  }

  /** One of the app's events with `id` and `state`. True the first time a file is heard of. */
  function downloadChanged(event) {
    const fresh = !files.has(event.id);
    const t = tabById(subOf(event.pane_id));
    // The store's page starts one for an extension, which the app takes over at once.
    if (/\.crx$/i.test(event.name || "") && /^https:\/\/chromewebstore\.google\.com\//i.test((t && t.url) || "")) return false;
    keep(event);
    offer();
    if (event.state !== "running" && !running().length) {
      endedAt = Date.now();
      clearTimeout(endTimer);
      endTimer = setTimeout(paintButton, KEEP_MS + 50);
    }
    paintButton();
    paintList();
    return fresh;
  }

  /** The app's answer for one file, or for the list. Any page of this window may ask. */
  async function tell(what, id) {
    const file = files.get(id);
    const own = file && tabById(file.sub);
    const up = own && !own.asleep ? own : tabs.find((t) => !t.asleep && !isOwn(t));
    const params = id === undefined ? { do: what } : { id, do: what };
    const res = await askApp("browser_pane_command", [myTab + "::" + ((up && up.id) || activeTab), "download", params]);
    if (!res || res.ok === false) throw new Error((res && res.error) || "Ducky didn't answer.");
    return res;
  }

  async function press(id, what) {
    let problem = "";
    try {
      await tell(what, id);
    } catch (err) {
      if (err.message !== "cancelled") problem = err.message; // the person's own no is no error
    }
    const file = files.get(id);
    if (file) file.problem = problem;
    paintList();
  }

  /* ── The list ── */

  function make(tag, cls = "", text = "") {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text) el.textContent = text;
    return el;
  }

  const UNITS = [["GB", 1024 ** 3, 1], ["MB", 1024 ** 2, 0], ["KB", 1024, 0]];

  /** "12 of 40 MB"; "12 MB" when the whole isn't known. */
  function sizeWords(bytes, total) {
    const [unit, size, digits] = UNITS.find(([, least]) => Math.max(bytes, total) >= least) || UNITS[2];
    const n = (v) => String(Number((v / size).toFixed(digits)));
    return (total > 0 && bytes < total ? n(bytes) + " of " + n(total) : n(Math.max(bytes, total))) + " " + unit;
  }

  function stateWords(f) {
    if (f.state === "stopped") return f.why || "Stopped";
    const size = f.bytes || f.total ? sizeWords(f.bytes, f.total) : "";
    return [f.state === "running" ? f.why : "", size].filter(Boolean).join(", ") || (f.state === "running" ? "Starting…" : "Done");
  }

  function buttonsOf(f) {
    if (f.state === "done") return [["Open", "open"], ["Show in folder", "show"]];
    const on = f.resume ? [["Resume", "resume"]] : f.state === "running" ? [["Pause", "pause"]] : [];
    return f.state === "running" ? [...on, ["Cancel", "cancel"]] : on;
  }

  function newRow(id) {
    const row = { el: make("div", "dl-row"), name: make("strong"), words: make("p"), program: make("p", "dl-program"),
      problem: make("p", "dl-problem"), bar: make("div", "dl-bar"), fill: make("span"), buttons: make("div", "dl-buttons"), shape: "" };
    row.el.dataset.download = id;
    row.bar.append(row.fill);
    row.el.append(row.name, row.bar, row.words, row.program, row.problem, row.buttons);
    return row;
  }

  /** Each file keeps its row and its buttons while they mean the same: the app speaks four times
   *  a second, and a button built anew under the mouse loses the click. */
  function paintRow(row, f) {
    row.name.textContent = row.name.title = f.name;
    row.bar.hidden = f.state !== "running" || !f.total;
    row.fill.style.width = f.total ? Math.min(100, (f.bytes / f.total) * 100) + "%" : "0";
    row.words.textContent = stateWords(f);
    row.program.textContent = f.program ? "This is a program. Open it only if you trust the site it came from." : "";
    row.problem.textContent = f.problem;
    const buttons = buttonsOf(f);
    const shape = buttons.join();
    if (shape === row.shape) return;
    row.shape = shape;
    row.buttons.replaceChildren(...buttons.map(([label, what]) => {
      const b = make("button", "notice-btn", label);
      b.type = "button";
      b.addEventListener("click", () => press(f.id, what));
      return b;
    }));
  }

  /** "d12" after "d9": the newest first. */
  function newestFirst(a, b) {
    return String(b.id).localeCompare(String(a.id), undefined, { numeric: true });
  }

  function paintList() {
    if (!list) return;
    let after = list.said;
    for (const f of [...files.values()].sort(newestFirst)) {
      if (!list.rows.has(f.id)) list.rows.set(f.id, newRow(f.id));
      const row = list.rows.get(f.id);
      paintRow(row, f);
      if (after.nextSibling !== row.el) after.after(row.el);
      after = row.el;
    }
    if (!list.asked) list.said.textContent = files.size ? "" : "One moment…";
    else list.said.textContent = list.why || (files.size ? "" : "No downloads yet.");
  }

  async function open() {
    if (list) return hideOver();
    const mine = { box: make("div", "dl-list"), said: make("p"), rows: new Map(), asked: false, why: "" };
    mine.box.tabIndex = -1;
    mine.box.setAttribute("role", "dialog");
    mine.box.setAttribute("aria-label", "Downloads");
    mine.box.append(make("h3", "", "Downloads"), mine.said);
    list = mine;
    paintList();
    paintButton();
    button.setAttribute("aria-expanded", "true");
    showOver(mine.box, () => {
      if (list !== mine) return;
      list = null;
      button.setAttribute("aria-expanded", "false");
      paintButton();
    });
    mine.box.focus({ preventScroll: true });
    try {
      // Files of this Browser's other windows too, and those from before this page loaded.
      for (const f of (await tell("list")).downloads || []) if (f && f.id && !(files.get(f.id) || {}).problem) keep(f);
    } catch (err) {
      mine.why = files.size ? "" : "The downloads can't be read: " + err.message;
    }
    mine.asked = true;
    paintButton();
    paintList();
  }

  /** The menu has a row for the list as soon as the app keeps one. */
  function offer() {
    const can = features.includes("downloads") || files.size > 0;
    if (can) window.openDownloads = open;
    else if (window.openDownloads === open) delete window.openDownloads;
  }

  window.addEventListener("ducky-profiles", offer);
  window.downloadChanged = downloadChanged;
})();
