"use strict";

/* ── The menu at the right end of the toolbar: profiles, Google account, settings ── */

(() => {
  const GOOGLE = [
    ["Switch account", "https://accounts.google.com/AccountChooser?continue=https%3A%2F%2Fwww.google.com%2F"],
    ["Add another account", "https://accounts.google.com/AddSession?continue=https%3A%2F%2Fwww.google.com%2F"],
    ["Manage your Google Account", "https://myaccount.google.com/"],
    ["Sign out of Google", "https://accounts.google.com/Logout"],
  ];
  const WIDTH = 260;
  const GAP = 8; // between the menu and the edges of the panel

  const style = document.createElement("style");
  style.textContent = `
  #ducky-menu {
    position: absolute;
    z-index: 300;
    overflow: auto;
    padding: 4px;
    background: #1a1a1e;
    border: 1px solid var(--border);
    border-radius: 8px;
    box-shadow: 0 10px 28px rgba(0, 0, 0, 0.55);
    color: var(--text);
    font-size: 12px;
    outline: none;
  }
  #ducky-menu hr { border: none; border-top: 1px solid var(--border); margin: 4px 2px; }
  #ducky-menu h3 { margin: 0; padding: 6px 8px 2px; font-size: 11px; font-weight: 500; color: var(--text-dim); }
  #ducky-menu .dm-now, #ducky-menu button { display: flex; align-items: center; gap: 8px; width: 100%; padding: 6px 8px; }
  #ducky-menu .dm-now { font-weight: 600; }
  #ducky-menu button {
    border: none;
    border-radius: 5px;
    background: transparent;
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
    outline: none;
  }
  #ducky-menu button:hover, #ducky-menu button:focus { background: rgba(255, 255, 255, 0.07); }
  #ducky-menu button:focus-visible { box-shadow: inset 0 0 0 1px var(--accent); }
  #ducky-menu[aria-busy="true"] button { opacity: 0.5; cursor: default; }
  #ducky-menu .dm-name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  #ducky-menu .dm-circle {
    flex: 0 0 auto;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    color: #111;
    font-size: 11px;
    font-weight: 600;
    line-height: 20px;
    text-align: center;
  }
  #ducky-menu .dm-error { margin: 0; padding: 6px 8px; line-height: 1.4; color: var(--insecure); }
  #ducky-menu .dm-error:empty { display: none; }`;
  document.head.append(style);

  let menu = null;     // the open menu
  let busy = false;    // a row waits for its answer
  let problem = "";
  let pressed = false; // the button was pressed while the menu was open

  const can = (what) => features.includes(what);

  /** The rows as [text, what a press does, the profile it stands for]; a string is a heading, null a line. */
  function rows() {
    // An app without private windows would open one with everybody's logins in it.
    const window_ = can("private") ? [["New private window", () => wait(() => askBoot("private-window"))]] : [];
    const settings_ = ["Settings", () => leave(() => openSettings(""))];
    if (isPrivate) return [...window_, settings_];
    const list = [];
    if (can("profiles")) {
      for (const p of profiles) if (p.id !== profile.id) list.push([p.name, () => wait(() => openProfile(p.id)), p]);
      list.push(["Add a profile", () => wait(addProfile)]);
      list.push(["Manage profiles", () => leave(() => openSettings("profiles"))], null);
    }
    list.push("Google account");
    for (const [text, url] of GOOGLE) list.push([text, () => leave(() => openTab(url))]);
    list.push(null, ...window_, ["History", () => leave(() => openSettings("history"))]);
    if (can("extensions")) list.push(["Extensions", () => leave(() => openSettings("extensions"))]);
    list.push(["Clear browsing data", () => leave(() => openSettings("privacy"))], settings_);
    return list;
  }

  /** `id` is also the message's own number, so the profile's goes along as `profileId`. */
  function openProfile(id) {
    return askBoot("profile", { op: "open", id, profileId: id });
  }

  /** The next free name and colour come from ui/boot.js, which knows every profile. */
  async function addProfile() {
    const made = (await askBoot("profile", { op: "add" })).profile;
    await openProfile(made.id);
  }

  /** Close the menu, then do it. */
  function leave(work) {
    close();
    work();
  }

  /** Do it with the menu still there: an error is said in it. */
  async function wait(work) {
    const mine = menu;
    busy = true;
    problem = "";
    render();
    try {
      await work();
      busy = false;
      if (menu === mine) close();
    } catch (err) {
      busy = false;
      problem = String((err && err.message) || err);
      if (menu === mine) render();
    }
  }

  function circle(p) {
    const el = document.createElement("span");
    el.className = "dm-circle";
    el.style.background = p.color;
    el.textContent = (Array.from(p.name)[0] || "").toUpperCase();
    el.setAttribute("aria-hidden", "true");
    return el;
  }

  function named(el, text, p) {
    const name = document.createElement("span");
    name.className = "dm-name";
    name.textContent = text;
    if (p) el.append(circle(p));
    el.append(name);
    el.title = text;
    return el;
  }

  function rowElement(row) {
    if (row === null) return document.createElement("hr");
    if (typeof row === "string") {
      const head = document.createElement("h3");
      head.textContent = row;
      return head;
    }
    const [text, act, p] = row;
    const el = named(document.createElement("button"), text, p);
    el.type = "button";
    el.tabIndex = -1;
    el.dataset.row = p ? "profile " + p.id : text;
    el.setAttribute("role", "menuitem");
    el.addEventListener("click", () => { if (!busy) act(); });
    return el;
  }

  function items() {
    return [...menu.querySelectorAll('[role="menuitem"]')];
  }

  function render() {
    if (!menu) return;
    const at = menu.contains(document.activeElement) && document.activeElement.dataset.row;
    const all = rows().map(rowElement);
    if (can("profiles") && !isPrivate) {
      const now = named(document.createElement("div"), profile.name, profile);
      now.classList.add("dm-now");
      all.unshift(now);
    }
    const error = document.createElement("p");
    error.className = "dm-error";
    error.setAttribute("role", "alert");
    error.textContent = problem;
    menu.replaceChildren(error, ...all);
    menu.setAttribute("aria-busy", String(busy));
    // The row the person was on, or the menu itself: the keys must go on working.
    if (at) (items().find((el) => el.dataset.row === at) || menu).focus();
    if (problem) menu.scrollTop = 0;
    place();
  }

  /** Under the button, inside the panel: a low panel scrolls it, a very low one moves it up. */
  function place() {
    if (!menu) return;
    const app = els.app.getBoundingClientRect();
    const button = els.menu.getBoundingClientRect();
    const width = Math.min(WIDTH, app.width - 2 * GAP);
    menu.style.width = width + "px";
    menu.style.maxHeight = "none";
    const least = Math.min(menu.offsetHeight, 140);
    const top = Math.max(GAP, Math.min(button.bottom - app.top + 4, app.height - GAP - least));
    menu.style.maxHeight = Math.max(0, app.height - top - GAP) + "px";
    menu.style.top = top + "px";
    menu.style.left = Math.max(GAP, Math.min(button.right - app.left - width, app.width - width - GAP)) + "px";
    reportBounds();
  }

  function open() {
    closeSuggest();
    closeSiteInfo();
    menu = document.createElement("div");
    menu.id = "ducky-menu";
    menu.tabIndex = -1;
    menu.setAttribute("role", "menu");
    menu.setAttribute("aria-label", "Browser menu");
    menu.addEventListener("keydown", onKey);
    busy = false;
    problem = "";
    els.app.append(menu);
    const mine = menu;
    showOver(menu, () => closed(mine));
    els.menu.setAttribute("aria-expanded", "true");
    render();
    items()[0].focus();
  }

  function close() {
    if (menu) hideOver();
  }

  function closed(mine) {
    if (menu !== mine) return;
    const focus = document.activeElement;
    const ours = !focus || focus === document.body || mine.contains(focus);
    menu = null;
    mine.remove();
    els.menu.setAttribute("aria-expanded", "false");
    if (ours) els.menu.focus({ preventScroll: true });
  }

  function onKey(e) {
    const all = items();
    const i = all.indexOf(document.activeElement);
    const to = {
      ArrowDown: (i + 1) % all.length,
      ArrowUp: (i > 0 ? i : all.length) - 1,
      Home: 0,
      End: all.length - 1,
    }[e.key];
    if (to !== undefined) all[to].focus();
    else if (e.key === "Escape" || e.key === "Tab") close();
    else return; // Enter and Space press the row by themselves
    e.preventDefault();
    e.stopPropagation();
  }

  els.menu.setAttribute("aria-haspopup", "menu");
  els.menu.setAttribute("aria-expanded", "false");
  // The press itself already closes the menu (it is outside it): the click after it must not open it again.
  window.addEventListener("pointerdown", (e) => {
    pressed = !!menu && els.menu.contains(e.target);
  }, true);
  els.menu.addEventListener("click", () => {
    const wasOpen = pressed || !!menu;
    pressed = false;
    if (wasOpen) close();
    else open();
  });
  window.addEventListener("ducky-profiles", render);
  window.addEventListener("resize", place);
})();
