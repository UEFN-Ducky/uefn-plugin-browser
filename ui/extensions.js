"use strict";

/* ── Extensions: the puzzle button's list, an extension's own window, and their settings ── */

(() => {
  const PANE = "xpopup";
  const STORE = "https://chromewebstore.google.com/";
  /** Chrome's own limits for an extension's window. */
  const MIN_SIDE = 25;
  const MAX_WIDTH = 800;
  const MAX_HEIGHT = 600;
  /** Until the app says how big the window wants to be. */
  const FIRST_SIZE = [320, 200];
  /** The padding and border of its frame (.ext-window), both sides together. */
  const AROUND = 12;

  const style = document.createElement("style");
  style.textContent = `
.ext-list, .ext-window { background: var(--dropdown-bg); border: 1px solid var(--border); border-radius: var(--radius);
  box-shadow: var(--shadow-dropdown); color: var(--fg); font-size: 12px; }
.ext-list { width: 260px; padding: 4px; }
.ext-list button { display: flex; align-items: center; gap: 9px; width: 100%; padding: 7px 9px; border: none; border-radius: 5px;
  background: transparent; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.ext-list button:hover:not(:disabled), .ext-list button:focus-visible { background: var(--tab-hover); outline: none; }
.ext-list button:disabled { opacity: 0.6; cursor: default; }
.ext-list .ext-name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ext-list .ext-more { margin-top: 4px; border-top: 1px solid var(--border); border-radius: 0 0 5px 5px; color: var(--fg-dim); }
.ext-list .ext-more:first-child { margin-top: 0; border-top: none; }
.ext-line { margin: 0; padding: 8px 9px; color: var(--fg-dim); overflow-wrap: anywhere; }
.ext-icon { flex: 0 0 auto; width: 18px; height: 18px; border-radius: 4px; object-fit: contain; }
span.ext-icon { display: inline-flex; align-items: center; justify-content: center; background: var(--bg-hover);
  font-size: 10px; font-weight: 600; }
.ext-window { padding: 5px; overflow: hidden; }
.ext-view { display: flex; align-items: center; justify-content: center; }
.ext-bad { color: var(--red); }
.ext-settings { display: flex; flex-direction: column; gap: 10px; font-size: 13px; }
.ext-settings p { margin: 0; }
.ext-settings .ext-dim { color: var(--fg-dim); font-size: 12px; }
.ext-settings .ext-buttons { display: flex; flex-wrap: wrap; gap: 8px; }
.ext-settings input[type=text] { flex: 1 1 260px; min-width: 0; height: 30px; padding: 0 10px; border: 1px solid var(--border);
  border-radius: 6px; background: var(--input-bg); color: var(--fg); font: inherit; outline: none; }
.ext-settings input[type=text]:focus { border-color: var(--border-focus); }
.ext-settings [hidden] { display: none; }
.ext-row { display: flex; gap: 11px; padding: 11px 0; border-top: 1px solid var(--border); }
.ext-row .ext-icon { width: 28px; height: 28px; }
.ext-about { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; gap: 5px; overflow-wrap: anywhere; }
.ext-about ul { margin: 4px 0 0; padding-left: 18px; color: var(--fg-dim); font-size: 12px; }
.ext-about summary { cursor: pointer; color: var(--fg-dim); font-size: 12px; }
.ext-update { display: flex; flex-direction: column; align-items: flex-start; gap: 6px; padding: 8px 10px; border-radius: 6px;
  background: var(--bg-hover); }
.ext-row .ext-on { flex: 0 0 auto; align-self: flex-start; width: auto; padding: 2px; }
.ext-top { display: flex; flex-direction: column; gap: 8px; }
.ext-by-link summary { margin-bottom: 8px; color: var(--fg-dim); font-size: 12px; cursor: pointer; }
`;
  document.head.append(style);

  function make(tag, cls = "", text = "") {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text) el.textContent = text;
    return el;
  }

  function button(text, run, cls = "notice-btn") {
    const el = make("button", cls, text);
    el.type = "button";
    el.addEventListener("click", run);
    return el;
  }

  /** Its picture as the app read it from the extension, never one from the web. */
  function iconOf(ext) {
    if (!/^data:image\//i.test(ext.icon || "")) return make("span", "ext-icon", nameOf(ext).slice(0, 1).toUpperCase());
    const img = make("img", "ext-icon");
    img.alt = "";
    img.src = ext.icon;
    return img;
  }

  function nameOf(ext) {
    return String(ext.name || ext.id || "Extension");
  }

  /* ── What the app does ── */

  /** The app's answer; a "no" is an error with the app's own words. */
  async function ask(action, params = {}) {
    const res = await askApp("browser_pane_logins", [action, JSON.stringify(params)]);
    if (!res || res.ok === false) throw new Error((res && res.error) || "Ducky didn't answer.");
    return res;
  }

  async function list() {
    const { extensions } = await ask("extensions");
    return Array.isArray(extensions) ? extensions : [];
  }

  /* ── The puzzle button's list ── */

  let menu = null;

  async function openList() {
    if (menu) return hideOver();
    const box = make("div", "ext-list");
    box.setAttribute("aria-label", "Extensions");
    box.append(make("p", "ext-line", "One moment…"));
    showOver(box, () => { menu = null; });
    menu = box;
    let all = [];
    let problem = "";
    try {
      all = await list();
    } catch (err) {
      problem = err.message;
    }
    if (menu !== box) return;
    const on = all.filter((ext) => ext.on);
    const rows = on.map((ext) => {
      const row = button("", () => openExtension(ext), "ext-item");
      row.append(iconOf(ext), make("span", "ext-name", nameOf(ext)));
      row.title = nameOf(ext);
      row.disabled = !ext.popup && !ext.options;
      if (row.disabled) row.title += " works by itself: it has no window.";
      return row;
    });
    if (problem) rows.push(make("p", "ext-line ext-bad", problem));
    else if (all.length && !on.length) rows.push(make("p", "ext-line", "No extension is switched on."));
    const more = all.length || problem ? "Manage extensions" : "Add extensions from the Chrome Web Store";
    rows.push(button(more, () => openSettings("extensions"), "ext-more"));
    box.replaceChildren(...rows);
  }

  els.extensions.addEventListener("click", openList);

  /* ── An extension's window: a frame of ours, its page is a native one inside it ── */

  let win = null; // { frame, view, size, open, sent }
  /** The last window's page closes before the next one opens: they share the pane. */
  let closing = Promise.resolve();

  function openExtension(ext) {
    if (!ext.popup) return void openTab(`ducky-extension:${ext.id}/options`);
    const frame = make("div", "ext-window");
    frame.dataset.pane = PANE; // it takes the focus, which must not close it (showOver)
    frame.setAttribute("role", "dialog");
    frame.setAttribute("aria-label", nameOf(ext));
    const view = make("div", "ext-view");
    view.append(make("p", "ext-line", "Opening…"));
    frame.append(view);
    const mine = { frame, view, size: FIRST_SIZE, open: false, failed: false, sent: "" };
    showOver(frame, () => {
      win = null;
      watch.unobserve(frame);
      closing = call("browser.close", { tab: PANE }).catch(() => {});
    });
    win = mine;
    watch.observe(frame);
    fit();
    closing
      .then(() => (win === mine ? call("browser.open", { tab: PANE, url: `ducky-extension:${ext.id}/popup` }) : null))
      .then((res) => {
        if (win !== mine) return;
        if (!res || res.ok === false) throw new Error((res && res.error) || "The extension's window couldn't be opened.");
        mine.open = true;
        fit();
      })
      .catch((err) => {
        // Its page said something already: only the answer came late.
        if (win === mine && !mine.open) fail(mine, err.message);
      });
  }

  function fail(mine, why) {
    mine.failed = true;
    mine.open = false;
    mine.view.replaceChildren(make("p", "ext-line ext-bad", String(why)));
    mine.size = FIRST_SIZE;
    fit();
    closing = call("browser.close", { tab: PANE }).catch(() => {});
  }

  function side(want, most) {
    const n = Number(want);
    return Math.round(Math.min(Math.max(Number.isFinite(n) ? n : MIN_SIDE, MIN_SIDE), Math.max(most, MIN_SIDE)));
  }

  /** The frame as big as the extension wants it, inside the panel and under the button; then
   *  its page onto it. */
  function fit() {
    if (!win) return;
    const { frame, view, size } = win;
    const app = els.app.getBoundingClientRect();
    const at = els.extensions.getBoundingClientRect();
    const width = side(size[0], Math.min(MAX_WIDTH, app.width - 16 - AROUND));
    const room = app.bottom - frame.getBoundingClientRect().top - 8;
    view.style.width = width + "px";
    view.style.height = side(size[1], Math.min(MAX_HEIGHT, room - AROUND)) + "px";
    // Its right edge under the button's, unless that pushes it out at the left.
    const right = Math.max(8, Math.min(app.right - at.right, app.width - width - AROUND - 8));
    frame.style.right = right + "px";
    if (win.open) place(win);
  }

  function place(mine) {
    const r = mine.view.getBoundingClientRect();
    const where = { x: r.x, y: r.y, width: r.width, height: r.height };
    const key = JSON.stringify(where);
    if (key === mine.sent) return;
    mine.sent = key;
    call("browser.bounds", { tab: PANE, ...where, visible: true, holes: [] })
      .then((res) => { if (!res || res.ok === false) mine.sent = ""; })
      .catch(() => { mine.sent = ""; });
  }

  const watch = new ResizeObserver(fit);
  window.addEventListener("resize", fit);

  /** The app's events of that page (ui/index.html hands them over). */
  window.onExtensionWindow = (ev) => {
    if (!win) return;
    if (ev.type === "browser_pane_close_window") return hideOver();
    if (win.failed) return;
    if (ev.failed) return fail(win, ev.failed);
    win.open = true;
    if (Array.isArray(ev.size) && ev.size.length === 2) win.size = ev.size;
    fit();
  };

  /* ── The settings' section ── */

  let shown = null; // { box, link, add, said, rows, shape }
  /** An extension being added outlives a look at another tab: { said, bad, busy }. */
  let adding = { said: "", bad: false, busy: false };

  function mount(root) {
    unmount();
    const box = make("div", "ext-settings");
    // No <form>: the frame Ducky shows this page in may not submit one, and says nothing.
    const entry = make("div", "ext-buttons");
    const link = make("input");
    link.type = "text";
    link.spellcheck = false;
    link.placeholder = "Link from the Chrome Web Store";
    link.setAttribute("aria-label", link.placeholder);
    const send = () => addExtension(link.value.trim());
    link.addEventListener("keydown", (e) => { if (e.key === "Enter") send(); });
    const add = button("Add", send, "notice-btn main");
    entry.append(link, add);
    const buttons = make("div", "ext-buttons");
    const fill = button("Add the extension from the open tab", () => {
      link.value = storePage();
      link.focus();
    });
    fill.hidden = !storePage();
    const store = button("Open the Chrome Web Store", () => openTab(STORE));
    const said = make("p");
    said.setAttribute("role", "status");
    const rows = make("div", "ext-rows");
    const intro = make("p", "ext-dim", "Only you can add extensions, never an agent or a plugin: Ducky asks you each time.");
    const top = make("div", "ext-top");
    box.append(intro, top, said, rows);
    root.append(box);
    const mine = { box, link, add, said, rows, shape: null };
    /** The store's own button adds one where the app can do that; the link box is then for the
     *  rare case. An older app needs the link. */
    mine.arrange = () => {
      const byButton = features.includes("store_page");
      if (mine.shape === byButton) return;
      mine.shape = byButton;
      buttons.replaceChildren(store, ...(byButton ? [] : [fill]));
      if (!byButton) return top.replaceChildren(entry, buttons);
      store.classList.add("main");
      const fold = make("details", "ext-by-link");
      const inside = make("div", "ext-buttons");
      inside.append(entry, fill);
      fold.append(make("summary", "", "Add by link"), inside);
      fold.open = !!link.value || adding.busy || adding.bad;
      top.replaceChildren(buttons, make("p", "ext-dim", "Press Add to Chrome there."), fold);
    };
    shown = mine;
    mine.arrange();
    paintAdding();
    refresh();
  }

  function unmount() {
    if (shown) shown.box.remove();
    shown = null;
  }

  // What the app can do may be known only now.
  window.addEventListener("ducky-profiles", () => { if (shown) shown.arrange(); });

  // One was added on the store's page, switched or removed elsewhere (ui/boot.js says it).
  window.addEventListener("message", (ev) => {
    const d = ev.data;
    if (d && d.channel === BOOT && d.type === "extensions" && ev.source === parent) refresh();
  });

  /** The store page open in this window, the one looked at last, or "". */
  function storePage() {
    const open = tabs.filter((t) => String(t.url).startsWith(STORE + "detail/"));
    open.sort((a, b) => (b.shownAt || 0) - (a.shownAt || 0));
    return open.length ? open[0].url : "";
  }

  function paintAdding() {
    if (!shown) return;
    shown.add.disabled = adding.busy;
    shown.said.textContent = adding.said;
    shown.said.hidden = !adding.said;
    shown.said.className = adding.bad ? "ext-bad" : "ext-dim";
  }

  function sayAdding(said, { bad = false, busy = false } = {}) {
    adding = { said, bad, busy };
    paintAdding();
  }

  async function addExtension(link) {
    if (adding.busy) return;
    if (!link) return sayAdding("Paste the extension's link from the Chrome Web Store first.", { bad: true });
    sayAdding("Getting it from the store… Ducky asks you before it is added.", { busy: true });
    try {
      await ask("extension_add", { link });
    } catch (err) {
      if (err.message === "cancelled") sayAdding("Nothing was added.");
      else sayAdding(err.message, { bad: true });
      return;
    }
    sayAdding("");
    if (shown) shown.link.value = "";
    await refresh();
  }

  let round = 0;

  /** The list as the app has it now. `problems`: what just went wrong, by extension. */
  async function refresh(problems = {}) {
    const mine = shown;
    if (!mine) return;
    const turn = ++round;
    let rows;
    try {
      if (!(await kitReady())) throw new Error("update UEFN Ducky first.");
      const all = await list();
      rows = all.length ? all.map((ext) => rowOf(ext, problems[ext.id])) : [make("p", "ext-dim", "No extensions yet.")];
    } catch (err) {
      rows = [make("p", "ext-bad", "The extensions can't be read: " + err.message)];
    }
    if (shown === mine && turn === round) mine.rows.replaceChildren(...rows);
  }

  function rowOf(ext, problem) {
    const row = make("div", "ext-row");
    row.dataset.extension = ext.id;
    const about = make("div", "ext-about");
    const head = make("div");
    head.append(make("strong", "", nameOf(ext)), " ", make("span", "ext-dim", String(ext.version || "")));
    about.append(head);
    if (ext.description) about.append(make("p", "ext-dim", String(ext.description)));
    for (const wrong of [ext.error, problem]) if (wrong) about.append(make("p", "ext-bad", String(wrong)));

    /** One change: the row waits, then the app's list says how it is now. */
    const change = async (action, params = {}, no = "") => {
      for (const el of row.querySelectorAll("button, input")) el.disabled = true;
      let wrong = "";
      try {
        await ask(action, { id: ext.id, ...params });
      } catch (err) {
        wrong = err.message === "cancelled" ? no : err.message;
      }
      await refresh(wrong ? { [ext.id]: wrong } : {});
    };

    if (ext.update) about.append(updateOf(ext, change));
    const rights = Array.isArray(ext.rights) ? ext.rights : [];
    if (rights.length) {
      const fold = make("details");
      fold.append(make("summary", "", "What it may do"), listOf(rights));
      about.append(fold);
    }
    const buttons = make("div", "ext-buttons");
    if (ext.options) buttons.append(button("Options", () => openTab(`ducky-extension:${ext.id}/options`)));
    buttons.append(button("Remove", () => change("extension_remove")));
    about.append(buttons);

    // A refusal draws the row anew, as the app has it: the switch is back where it was.
    const on = DuckyKit.toggle({ label: "", value: !!ext.on, onChange: (now) => change("extension_set", { on: now }) });
    on.el.classList.add("ext-on");
    on.el.setAttribute("aria-label", nameOf(ext) + " on");
    row.append(iconOf(ext), about, on.el);
    return row;
  }

  function listOf(lines) {
    const ul = make("ul");
    ul.append(...lines.map((line) => make("li", "", String(line))));
    return ul;
  }

  function updateOf(ext, change) {
    const box = make("div", "ext-update");
    const wants = Array.isArray(ext.wants) ? ext.wants : [];
    box.append(make("span", "", `Version ${ext.update} ${wants.length ? "wants new rights:" : "is ready."}`));
    if (wants.length) box.append(listOf(wants));
    box.append(button("Update", () => change("extension_update", {}, "Nothing was updated.")));
    return box;
  }

  window.extensionSettings = { mount, unmount };
})();
