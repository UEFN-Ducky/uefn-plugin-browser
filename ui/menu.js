"use strict";

/* ── The menu at the right end of the toolbar: the Google account, the blocker, pages, settings ── */

(() => {
  // A sign-in ends on myaccount.google.com: there the app reads who it is.
  const DONE = "?continue=" + encodeURIComponent("https://myaccount.google.com/");
  const SIGN_IN = "https://accounts.google.com/ServiceLogin" + DONE;
  const SWITCH = "https://accounts.google.com/AccountChooser" + DONE;
  const ADD = "https://accounts.google.com/AddSession" + DONE;
  const MANAGE = "https://myaccount.google.com/";
  const SIGN_OUT = "https://accounts.google.com/Logout";
  const WIDTH = 270;
  const GAP = 8; // between the menu and the edges of the panel

  const style = document.createElement("style");
  style.textContent = `
  #ducky-menu {
    position: absolute;
    z-index: 300;
    overflow: auto;
    padding: 4px;
    background: var(--dropdown-bg);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    box-shadow: var(--shadow-dropdown);
    color: var(--text);
    font-size: 12px;
    outline: none;
  }
  #ducky-menu hr { border: none; border-top: 1px solid var(--border); margin: 4px 2px; }
  #ducky-menu h3 { margin: 0; padding: 6px 8px 2px; font-size: 11px; font-weight: 500; color: var(--text-dim); }
  #ducky-menu .dm-account { display: flex; align-items: center; gap: 10px; padding: 8px; }
  #ducky-menu .dm-account > :first-child { flex: 0 0 auto; width: 32px; height: 32px; border-radius: 50%; object-fit: cover; }
  #ducky-menu .dm-account > svg { padding: 6px; background: var(--card); color: var(--text-dim); }
  #ducky-menu .dm-who { min-width: 0; }
  #ducky-menu .dm-who > * { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  #ducky-menu .dm-who strong { display: block; font-weight: 600; }
  #ducky-menu .dm-who span { display: block; font-size: 11px; color: var(--text-dim); }
  #ducky-menu button {
    display: flex;
    align-items: center;
    gap: 10px;
    width: 100%;
    padding: 6px 8px;
    border: none;
    border-radius: 5px;
    background: transparent;
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
    outline: none;
  }
  #ducky-menu button:hover, #ducky-menu button:focus { background: var(--tab-hover); }
  #ducky-menu button:active { background: var(--btn-pressed); }
  #ducky-menu button:focus-visible { box-shadow: inset 0 0 0 1px var(--border-focus); }
  #ducky-menu button[aria-disabled="true"], #ducky-menu[aria-busy="true"] button { opacity: 0.5; cursor: default; }
  #ducky-menu button > svg { flex: 0 0 auto; color: var(--text-dim); }
  #ducky-menu .dm-name { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  #ducky-menu .dm-side { flex: 0 0 auto; font-size: 11px; color: var(--text-dim); }
  #ducky-menu .dm-side:empty { display: none; }
  #ducky-menu .dm-switch { position: relative; flex: 0 0 auto; width: 28px; height: 16px; border-radius: 8px;
    background: var(--border); transition: background-color 0.15s ease; }
  #ducky-menu .dm-switch::after { content: ""; position: absolute; top: 2px; left: 2px; width: 12px; height: 12px;
    border-radius: 50%; background: var(--fg); transition: transform 0.15s ease; }
  #ducky-menu [aria-checked="true"] .dm-switch { background: var(--green); }
  #ducky-menu [aria-checked="true"] .dm-switch::after { transform: translateX(12px); background: var(--on-green); }
  #ducky-menu [aria-checked="true"] > svg { color: var(--green); }
  #ducky-menu .dm-error { margin: 0; padding: 6px 8px; line-height: 1.4; color: var(--insecure); }
  #ducky-menu .dm-error:empty { display: none; }
  @media (prefers-reduced-motion: reduce) {
    #ducky-menu .dm-switch, #ducky-menu .dm-switch::after { transition: none; }
  }`;
  document.head.append(style);

  let menu = null;     // the open menu
  let busy = false;    // a row waits for its answer
  let problem = "";

  const can = (what) => features.includes(what);
  const page = (icon, text, url) => ({ icon, text, act: () => leave(() => openTab(url)) });
  const settingsRow = (icon, text, section) => ({ icon, text, act: () => leave(() => openSettings(section)) });

  /** The account and what can be done with it. An app that can't tell who is signed in gets the
   *  four ways to Google under a heading. A private window has nobody's logins. */
  function accountRows() {
    if (isPrivate) return [];
    if (googleAccount && !googleAccount.signed_in) return [page("signIn", "Sign in to Google", SIGN_IN), null];
    return [
      googleAccount ? { account: googleAccount } : "Google account",
      page("people", "Switch account", SWITCH),
      page("personAdd", "Add another account", ADD),
      page("card", "Manage your Google Account", MANAGE),
      page("signOut", googleAccount ? "Sign out" : "Sign out of Google", SIGN_OUT),
      null,
    ];
  }

  /** The rows as { icon, text, act }; a string is a heading, null a line. */
  function rows() {
    const list = accountRows();
    if (shieldInfo()) list.push({ shield: true });
    list.push({ icon: "plus", text: "New tab", act: () => leave(() => openTab(homepage)) });
    // An app without private windows would open one with everybody's logins in it.
    if (can("private")) {
      list.push({ icon: "private", text: "New private window", act: () => wait(() => askBoot("private-window")) });
    }
    if (canZen()) list.push({ icon: "zen", text: "Zen mode", side: "F11", act: () => wait(toggleZen) });
    if (!isPrivate) list.push(settingsRow("history", "History", "history"));
    // ui/downloads.js has the list.
    if (window.openDownloads) list.push({ icon: "download", text: "Downloads", act: () => leave(() => window.openDownloads()) });
    if (!isPrivate && can("extensions")) list.push(settingsRow("puzzle", "Extensions", "extensions"));
    if (!isPrivate) list.push(settingsRow("trash", "Clear browsing data", "privacy"));
    list.push(settingsRow("settings", "Settings", ""));
    return list;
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

  function make(tag, cls = "", text = "") {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    el.textContent = text;
    return el;
  }

  function accountElement({ name, email }) {
    const el = make("div", "dm-account");
    const who = make("div", "dm-who");
    who.append(make("strong", "", name || email || "Signed in to Google"));
    if (name && email) who.append(make("span", "", email));
    el.title = [name, email].filter(Boolean).join(", ");
    el.append(accountPicture(32), who);
    return el;
  }

  function button(icon, text, side, act) {
    const el = make("button");
    el.type = "button";
    el.tabIndex = -1;
    el.dataset.row = text;
    el.title = text;
    el.setAttribute("role", "menuitem");
    el.append(lineIcon(icon), make("span", "dm-name", text), make("span", "dm-side", side));
    el.addEventListener("click", () => { if (!busy) act(); });
    return el;
  }

  /** The blocker for the site on screen. A press keeps the menu open: its page loads anew. */
  function shieldElement() {
    const el = button("shield", "Block ads here", "", () => toggleShield());
    el.dataset.shield = "";
    el.setAttribute("role", "menuitemcheckbox");
    el.append(make("span", "dm-switch"));
    paintSwitch(el);
    return el;
  }

  function paintSwitch(el) {
    const { site, on, count, basic } = shieldInfo();
    el.setAttribute("aria-checked", String(on));
    el.setAttribute("aria-disabled", String(!site));
    el.querySelector(".dm-side").textContent = count > 99 ? "99+" : count > 0 ? String(count) : "";
    const said = !site ? "Ads and trackers are blocked on websites."
      : on ? `Ads and trackers are blocked on ${site}. Turn it off if the site doesn't work right.`
      : `Ads and trackers are allowed on ${site}.`;
    el.title = basic ? "Basic blocking. " + said : said;
  }

  function rowElement(row) {
    if (row === null) return make("hr");
    if (typeof row === "string") return make("h3", "", row);
    if (row.account) return accountElement(row.account);
    if (row.shield) return shieldElement();
    return button(row.icon, row.text, row.side || "", row.act);
  }

  function items() {
    return [...menu.querySelectorAll('[role^="menuitem"]')];
  }

  function render() {
    if (!menu) return;
    const at = menu.contains(document.activeElement) && document.activeElement.dataset.row;
    const error = make("p", "dm-error", problem);
    error.setAttribute("role", "alert");
    menu.replaceChildren(error, ...rows().map(rowElement));
    menu.setAttribute("aria-busy", String(busy));
    // The row the person was on, or the menu itself: the keys must go on working.
    if (at) (items().find((el) => el.dataset.row === at) || menu).focus();
    if (problem) menu.scrollTop = 0;
    place();
  }

  /** The page on screen said something of the blocker: only its row changes, a page says it often. */
  function shieldChanged() {
    if (!menu) return;
    const row = menu.querySelector("[data-shield]");
    if (!row !== !shieldInfo()) render();
    else if (row) paintSwitch(row);
  }

  /** Under the button, inside the panel: a low panel scrolls it, a very low one moves it up. */
  function place() {
    if (!menu) return;
    const app = els.app.getBoundingClientRect();
    const at = els.menu.getBoundingClientRect();
    const width = Math.min(WIDTH, app.width - 2 * GAP);
    menu.style.width = width + "px";
    menu.style.maxHeight = "none";
    const least = Math.min(menu.offsetHeight, 140);
    const top = Math.max(GAP, Math.min(at.bottom - app.top + 4, app.height - GAP - least));
    menu.style.maxHeight = Math.max(0, app.height - top - GAP) + "px";
    menu.style.top = top + "px";
    menu.style.left = Math.max(GAP, Math.min(at.right - app.left - width, app.width - width - GAP)) + "px";
    popFrom(menu, els.menu);
    reportBounds();
  }

  function open() {
    menu = make("div");
    menu.id = "ducky-menu";
    menu.tabIndex = -1;
    menu.setAttribute("role", "menu");
    menu.setAttribute("aria-label", "Browser menu");
    menu.addEventListener("keydown", onKey);
    busy = false;
    problem = "";
    const mine = menu;
    // Filled and in its place before it shows: the page gets its hole once, at the full size.
    els.app.append(menu);
    render();
    showOver(menu, () => closed(mine));
    els.menu.setAttribute("aria-expanded", "true");
    items()[0].focus();
    refreshAccount();
  }

  function close() {
    if (menu) hideOver();
  }

  function closed(mine) {
    if (menu !== mine) return;
    const focus = document.activeElement;
    const ours = !focus || focus === document.body || mine.contains(focus);
    menu = null;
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
  // A press while it is open closes it by itself, and its click never comes here (showOver).
  els.menu.addEventListener("click", () => {
    if (menu) close();
    else open();
  });
  for (const type of ["ducky-profiles", "ducky-account"]) window.addEventListener(type, render);
  window.addEventListener("ducky-shield", shieldChanged);
  window.addEventListener("resize", place);
})();
