"use strict";

/* ── ducky://settings: the Browser's settings, a page in a tab. Every change counts at once. ── */

let kitAsked = null;
/** Ducky's own controls (window.DuckyKit), true once they are here. An app without them: false. */
function kitReady() {
  if (window.DuckyKit) return Promise.resolve(true);
  if (!kitAsked) {
    kitAsked = new Promise((done) => {
      let tag = document.querySelector('script[src*="_kit/ducky.js"]');
      if (!tag) {
        tag = document.createElement("script");
        tag.src = "../../_kit/ducky.js";
        document.head.append(tag);
      }
      const over = () => done(!!window.DuckyKit);
      tag.addEventListener("load", over);
      tag.addEventListener("error", over);
      setTimeout(over, 5000); // it may have loaded before anybody listened
    });
  }
  return kitAsked;
}
kitReady();

(() => {
  const style = document.createElement("style");
  style.textContent = `
#settings-page { display: flex; align-items: flex-start; min-height: 100%; background: var(--bg); color: var(--fg);
  font-size: 13px; line-height: 1.45; }
#settings-page [hidden] { display: none !important; }
#settings-page nav { position: sticky; top: 0; flex: 0 0 190px; display: flex; flex-direction: column; gap: 2px; padding: 20px 10px; }
#settings-page nav button { display: flex; align-items: center; gap: 9px; padding: 8px 12px; border: none; border-radius: 8px; background: transparent;
  color: var(--fg-dim); font: inherit; text-align: left; white-space: nowrap; cursor: pointer; }
#settings-page nav button:hover { background: var(--bg-hover); color: var(--fg); }
#settings-page nav button[aria-current] { background: var(--tab-active); color: var(--accent); }
.sp-main { flex: 1 1 auto; min-width: 0; max-width: 680px; padding: 20px 24px 32px; }
.sp-main h1 { margin: 0 0 14px; font-size: 18px; font-weight: 600; }
.sp-part { margin: 0 0 14px; padding: 14px 16px; border: 1px solid var(--border); border-radius: 10px; background: var(--panel-header); }
.sp-part h2 { margin: 0 0 10px; font-size: 13px; font-weight: 600; }
.sp-hint { margin: 0 0 8px; font-size: 12px; color: var(--fg-dim); }
.sp-hint:last-child { margin-bottom: 0; }
.sp-hint:empty { display: none; }
.sp-now { margin-top: 10px; color: var(--fg); }
.sp-note { margin: 0 0 8px; font-size: 12px; color: var(--accent); }
.sp-field { display: flex; flex-direction: column; gap: 5px; margin: 0 0 12px; font-size: 12px; }
.sp-field:last-child { margin-bottom: 0; }
.sp-field > span { color: var(--fg-dim); }
.sp-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin: 0 0 8px; }
.sp-row > span { min-width: 0; overflow-wrap: anywhere; }
.sp-input { width: 100%; min-width: 0; height: 30px; padding: 0 10px; border: 1px solid var(--border); border-radius: 6px;
  background: var(--input-bg); color: inherit; font: inherit; }
.sp-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.sp-btn { flex: 0 0 auto; padding: 6px 12px; border: 1px solid var(--border); border-radius: 6px;
  background: var(--btn-bg); color: inherit; font: inherit; font-size: 12px; cursor: pointer; }
.sp-btn:hover:not(:disabled) { background: var(--btn-hover); }
.sp-btn:disabled { opacity: 0.5; cursor: default; }
.sp-btn.danger { border-color: var(--red); color: var(--red); }
.sp-say { min-height: 18px; margin: 0; font-size: 12px; color: var(--accent); }
.sp-kv { display: flex; justify-content: space-between; gap: 12px; margin-bottom: 6px; font-size: 12px; }
.sp-kv span { flex-shrink: 0; color: var(--fg-dim); }
.sp-kv strong { font-weight: 600; text-align: right; overflow-wrap: anywhere; }
.sp-list { margin: 8px 0; padding-left: 18px; font-size: 12px; color: var(--fg-dim); }
.sp-list:empty { display: none; }
.sp-mono { margin: 0 0 6px; font-family: ui-monospace, Consolas, monospace; font-size: 11px; word-break: break-all; color: var(--fg-dim); }
.sp-mono:empty { display: none; }
.sp-visit { display: flex; flex-direction: column; gap: 2px; width: 100%; padding: 8px 4px; border: none;
  border-bottom: 1px solid var(--border); background: transparent; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.sp-visit:hover { background: var(--bg-hover); }
.sp-visit span { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sp-visit-url { font-size: 11px; color: var(--fg-dim); }
.sp-visits { margin-bottom: 12px; }
#settings-page button:focus-visible, .sp-input:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
@media (max-width: 639px) {
  #settings-page { flex-direction: column; align-items: stretch; }
  #settings-page nav { z-index: 1; flex: 0 0 auto; flex-direction: row; overflow-x: auto; padding: 8px;
    background: var(--bg); border-bottom: 1px solid var(--border); }
  #settings-page nav button { flex: 0 0 auto; padding: 6px 10px; }
  .sp-main { padding: 14px 12px 24px; }
}
`;
  document.head.appendChild(style);

  const DAY_MS = 864e5;
  const HISTORY_SHOWN = 200;
  const CLEAR_TAB = "xclear";
  const CLEAR_WAIT_MS = 8000;

  /** `icon`: the inside of a 24 x 24 line drawing. */
  const SECTIONS = [
    { id: "extensions", title: "Extensions", draw: drawExtensions,
      there: () => has("extensions") && typeof extensionSettings !== "undefined",
      icon: '<path d="M4 8h4.6a2.5 2.5 0 1 1 4.8 0H18v4.6a2.5 2.5 0 1 1 0 4.8V21H4v-4.1a2.4 2.4 0 1 0 0-4.8z"/>' },
    { id: "logins", title: "Logins", draw: (view) => drawParts(view, [loginsPart(view)]),
      icon: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 018 0v3"/>' },
    { id: "agents", title: "Agents", draw: drawAgents,
      icon: '<rect x="4" y="9" width="16" height="11" rx="2"/><path d="M12 9V4M9 14v1M15 14v1"/>' },
    { id: "privacy", title: "Privacy and data", draw: drawPrivacy, icon: '<path d="M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6z"/>' },
    { id: "search", title: "New tab and search", draw: drawSearch, icon: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>' },
    { id: "history", title: "History", draw: drawHistory, icon: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>' },
    { id: "about", title: "About", draw: drawAbout, icon: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.01"/>' },
  ];
  /** What the sections were called before. */
  const OLD_NAMES = { general: "search", site: "about", security: "about", profiles: "logins" };

  let page = null; // { root, el, nav, main } while the settings are on screen
  let view = null; // the section shown: { id, box, say, leave: [], onShield }
  let wanted = "";

  /** An extension belongs to no private window: nothing of that one is kept. */
  function has(feature) {
    return !isPrivate && Array.isArray(features) && features.includes(feature);
  }

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text) e.textContent = text;
    return e;
  }

  function button(text, press, cls = "") {
    const b = el("button", ("sp-btn " + cls).trim(), text);
    b.type = "button";
    b.addEventListener("click", () => press(b));
    return b;
  }

  function part(title, name) {
    const p = el("section", "sp-part");
    p.dataset.part = name;
    if (title) p.append(el("h2", "", title));
    return p;
  }

  /** An app method's answer. A refusal or no answer comes back as {ok: false}: one shape for all. */
  function app(name, ...args) {
    return Promise.resolve()
      .then(() => askApp(name, args))
      .then((res) => res || { ok: false, error: "Ducky didn't answer" },
        (err) => ({ ok: false, error: (err && err.message) || String(err) }));
  }

  const askLogins = (action, ...rest) => app("browser_pane_logins", action, ...rest);

  /** The app doesn't have the method (an older one, Mac, Linux). */
  function missing(res) {
    return res.ok === false && /method not allowed|is not a function/i.test(String(res.error));
  }

  /** Write one setting now. False: it wasn't kept, and the person was told. */
  async function keep(id, value, say) {
    const before = settings[id];
    settings[id] = value;
    try {
      await call("prefs.set", { id, value });
      say("");
      return true;
    } catch (err) {
      settings[id] = before;
      say("This setting couldn't be saved: " + err.message);
      return false;
    }
  }

  /** A text counts on Enter, when its field is left, and when the page goes away under it. */
  function keepText(input, on, save) {
    let last = input.value.trim();
    const commit = async () => {
      const now = input.value.trim();
      if (now === last) return;
      const saving = save(now);
      const sent = last = input.value.trim(); // an emptied field may have its usual text back
      if ((await saving) === false && last === sent) last = null; // the next try writes it again
    };
    input.addEventListener("change", commit);
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") commit();
    });
    on.leave.push(commit);
    // What came from elsewhere is no change of the person's.
    return (text) => {
      if (document.activeElement === input) return;
      input.value = text;
      last = text.trim();
    };
  }

  /* ── The page and its sections ── */

  function resolve(name) {
    const id = String(name || "").replace(/^\/+|[/?#].*$/g, "").toLowerCase();
    const open = SECTIONS.filter((s) => !s.there || s.there());
    return open.find((s) => s.id === (OLD_NAMES[id] || id)) || open[0];
  }

  function build(root) {
    const box = el("div");
    box.id = "settings-page";
    const nav = el("nav");
    nav.setAttribute("aria-label", "Settings");
    for (const s of SECTIONS) {
      const b = el("button");
      b.type = "button";
      b.innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"' +
        ' stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + s.icon + "</svg>";
      b.append(s.title);
      b.dataset.section = s.id;
      b.addEventListener("click", () => {
        setAddress(s.id);
        go(s.id);
      });
      nav.append(b);
    }
    const main = el("main", "sp-main");
    box.append(nav, main);
    root.append(box);
    page = { root, el: box, nav, main };
  }

  /** The section pressed is the tab's address now: a restart brings it back. */
  function setAddress(section) {
    const tab = tabById(activeTab);
    if (!tab || !/^ducky:\/\/settings/i.test(tab.url)) return;
    tab.url = "ducky://settings/" + section;
    if (tab.state) tab.state.url = tab.url;
    currentUrl = tab.url;
    if (!urlFocused) els.url.value = tab.url;
    renderTabs();
  }

  function paintNav() {
    for (const b of page.nav.children) {
      const s = SECTIONS.find((x) => x.id === b.dataset.section);
      b.hidden = !!s.there && !s.there();
      if (view && view.id === s.id) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    }
  }

  function leave() {
    const old = view;
    view = null;
    if (!old) return;
    for (const done of old.leave) {
      try {
        done();
      } catch (err) {
        console.warn("[browser] leaving a settings section failed", err);
      }
    }
  }

  function go(name) {
    leave();
    wanted = name;
    const section = resolve(name);
    const line = el("p", "sp-say");
    line.setAttribute("role", "status");
    const box = el("div");
    box.id = "sp-" + section.id;
    view = { id: section.id, box, say: (text) => { line.textContent = text || ""; }, leave: [] };
    page.main.replaceChildren(el("h1", "", section.title), box, line);
    const mine = view;
    const draw = (there) => {
      if (view !== mine) return;
      if (there) section.draw(mine);
      else box.append(el("p", "sp-hint", "Update UEFN Ducky to change these settings."));
    };
    if (window.DuckyKit) draw(true);
    else kitReady().then(draw);
    paintNav();
    const now = page.nav.querySelector("[aria-current]");
    if (now && now.scrollIntoView) now.scrollIntoView({ block: "nearest", inline: "nearest" });
  }

  ownPages.settings = {
    title: "Settings",
    show(root, section) {
      if (!page || page.root !== root || !root.contains(page.el)) {
        ownPages.settings.hide();
        build(root);
      }
      go(section);
    },
    hide() {
      leave();
      if (page) page.el.remove();
      page = null;
    },
  };

  window.addEventListener("ducky-profiles", () => {
    if (!page) return;
    // What the app can do may be known only now: a section asked for before is there then.
    if (!view || resolve(wanted).id !== view.id) return go(wanted);
    paintNav();
  });

  window.addEventListener("message", (ev) => {
    const d = ev.data;
    // The page's own listener comes after this one and takes the new list in.
    if (d && d.channel === BOOT && d.type === "shield") setTimeout(() => { if (view && view.onShield) view.onShield(); }, 0);
  });

  /** Parts whose app method this app doesn't have stay hidden; with none left the page says why. */
  function drawParts(on, parts) {
    on.box.append(...parts.map((p) => p.el));
    Promise.all(parts.map((p) => p.ready)).then(() => {
      if (parts.every((p) => p.el.hidden)) on.box.append(el("p", "sp-hint", "This version of Ducky doesn't have these settings."));
    });
  }

  function drawAgents(on) {
    on.box.append(el("p", "sp-hint", "Agents only see tabs you turn on or they opened."));
    drawParts(on, [duckyLoginsPart(on), sitesPart(on)]);
  }

  /* ── Extensions: ui/extensions.js draws them ── */

  function drawExtensions(on) {
    extensionSettings.mount(on.box);
    on.leave.push(() => extensionSettings.unmount());
  }

  /* ── Logins ── */

  const LOGIN_CHOICES = [
    { value: "keep", label: "Keep my logins (recommended)" },
    { value: "lock", label: "Keep them, and lock them with Windows Hello while Ducky is closed" },
    { value: "private", label: "Private: forget them when the Browser closes" },
  ];

  /** What is true now, from the saved choice and the app's own state. */
  function nowLine(saved, st) {
    if (st.ok === false) return "Ducky can't tell how your logins are kept: " + (st.error || "no answer");
    if (saved === "private") return "Private: nothing is kept";
    if (st.vault === "locked") return "Locked with Windows Hello";
    if (st.vault === "gone") return st.why || "Windows Hello was reset, so the locked logins can't be opened.";
    if (st.vault === "blocked") return st.why || "Windows Hello can't be used right now, so the logins stay locked.";
    if (st.vault === "open" && saved === "lock") return "Unlocked until Ducky closes";
    return st.account ? "Kept on this PC, for the Ducky account you're signed in to" : "Kept on this PC";
  }

  /** The lock is chosen, yet closing Ducky wouldn't lock (its Windows Hello key is missing): the
   *  app says why in `why`, and a new key puts it right. */
  function wouldNotLock(saved, st) {
    return saved === "lock" && st.vault === "none" && !!st.why;
  }

  function extraLine(st) {
    if (st.ok === false) return "";
    if (!st.account && st.others) return "Sign in to Ducky to get your website logins back.";
    return st.vault === "gone" || st.vault === "blocked" ? "" : st.why || "";
  }

  function refusedWords(res) {
    if (res.error === "cancelled") return "Windows Hello was cancelled, so your logins stay as they were.";
    return "Windows Hello couldn't be set up: " + (res.error || "no answer");
  }

  function loginsPart({ say }) {
    let saved = settings.logins === "lock" || settings.logins === "private" ? settings.logins : "keep";
    let st = {};
    let busy = false;
    const box = part("How your logins are kept", "logins");
    const lockWhy = el("p", "sp-hint");
    const line = el("p", "sp-hint sp-now");
    const extra = el("p", "sp-hint");
    const session = DuckyKit.toggle({ label: "Stay signed in on sites that forget me", value: settings.keepSession !== false,
      onChange: async (on) => { if (!(await keep("keepSession", on, say))) session.set(!on); } });
    const sessionRow = el("div");
    const forgetRow = el("div", "sp-row");
    box.hidden = true; // until the app answers: an older one doesn't have it
    sessionRow.append(session.el, el("p", "sp-hint", "Not for banks and account pages."));

    const picker = DuckyKit.choices({ label: "How your logins are kept", options: LOGIN_CHOICES, value: saved, onChange: pick });
    const radios = {};
    [...picker.el.querySelectorAll('[role="radio"]')].forEach((b, i) => { radios[LOGIN_CHOICES[i].value] = b; });
    box.append(picker.el, lockWhy);
    const lockNow = button("Lock now", async (b) => {
      b.disabled = true;
      const res = await askLogins("lock");
      b.disabled = false;
      say(res.ok ? "" : "The logins couldn't be locked: " + (res.error || "no answer"));
      return refresh();
    });
    const again = button("Set up the lock again", async (b) => {
      b.disabled = true;
      const res = await askLogins("setup");
      b.disabled = false;
      say(res.ok ? "" : refusedWords(res));
      return refresh();
    });
    // Choosing Private counts at once. Deleting what was kept is a press of its own.
    const forget = button("Delete them", async (b) => {
      b.disabled = true;
      const res = await askLogins("forget");
      if (res.ok) return say("The logins kept so far were deleted.");
      b.disabled = false;
      say(res.error === "cancelled" ? "Nothing was deleted." : "The kept logins couldn't be deleted: " + (res.error || "no answer"));
    }, "danger");
    forgetRow.append(el("span", "", "Also delete the logins kept so far?"), forget);
    box.append(line, extra, lockNow, again, forgetRow, sessionRow, el("p", "sp-hint",
      "While the Browser is open, a program running as you could read this data. " +
      "A change counts for pages you open from now on."));

    function paint() {
      const hello = typeof st.hello === "string" ? st.hello : "";
      radios.keep.disabled = radios.private.disabled = busy;
      radios.lock.disabled = busy || !!hello;
      radios.lock.style.opacity = hello ? "0.55" : "";
      if (hello) lockWhy.textContent = hello;
      lockWhy.hidden = !lockWhy.textContent;
      line.textContent = box.dataset.ready ? nowLine(saved, st) : "";
      extra.textContent = extraLine(st);
      extra.hidden = !extra.textContent;
      lockNow.hidden = !(saved === "lock" && st.vault === "open");
      again.hidden = !wouldNotLock(saved, st);
      forgetRow.hidden = saved !== "private";
      sessionRow.hidden = saved === "private";
    }

    async function choose(value) {
      if (value !== saved) {
        busy = true;
        paint();
        const kept = await keep("logins", value, say);
        busy = false;
        if (kept) {
          saved = value;
          forget.disabled = false;
        }
      }
      picker.set(saved);
      paint();
    }

    // The lock counts only once Windows Hello made its key; otherwise the old choice comes back.
    async function pick(value) {
      if (busy || (value === "lock" && st.hello)) return picker.set(saved); // the arrow keys reach those too
      lockWhy.textContent = "";
      if (value !== "lock" || st.vault === "open" || st.vault === "locked") return choose(value);
      busy = true;
      paint();
      const res = await askLogins("setup");
      busy = false;
      if (!res.ok) {
        lockWhy.textContent = refusedWords(res);
        await choose(saved);
        return say(lockWhy.textContent);
      }
      await choose("lock");
      return refresh();
    }

    async function refresh() {
      st = await askLogins("state");
      box.dataset.ready = "1";
      box.hidden = missing(st);
      paint();
    }

    paint();
    return { el: box, ready: refresh() };
  }

  /* ── Agents: the logins saved for the person's duckies, and the sites agents may use ── */

  /** Seconds or milliseconds since 1970, or a date string; 0 when there is none. */
  function ms(v) {
    if (typeof v === "string") v = isNaN(Number(v)) ? Date.parse(v) : Number(v);
    if (typeof v !== "number" || !isFinite(v) || v <= 0) return 0;
    return v < 1e12 ? v * 1000 : v;
  }

  function dayWords(t) {
    return new Date(t).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  }

  function whenWords(t) {
    const d = new Date(t);
    const time = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
    const days = Math.round((new Date(t).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / DAY_MS);
    return time + " " + (days === 0 ? "today" : days === 1 ? "tomorrow" : dayWords(t));
  }

  function lineWith(text, label, press, cls = "") {
    const row = el("div", "sp-row");
    row.append(el("span", "", text), button(label, press, cls));
    return row;
  }

  function sitesPart({ say }) {
    const box = part("Sites agents may use", "sites");
    const rows = el("div");
    box.hidden = true;
    box.append(rows, el("p", "sp-hint", "Never: banks, payment and account pages."));

    function siteRow(text, host) {
      return lineWith(text, "Remove", async (b) => {
        b.disabled = true;
        const res = await app("browser_site_remove", host);
        if (res.ok !== false) {
          say("");
          return refresh();
        }
        b.disabled = false;
        say("That site couldn't be removed: " + (res.error || "no answer"));
      });
    }

    async function refresh() {
      const res = await app("browser_sites_list");
      box.hidden = missing(res);
      rows.replaceChildren();
      if (res.ok === false) {
        rows.append(el("p", "sp-hint", "Ducky can't list the sites right now: " + (res.error || "no answer")));
      } else {
        const until = ms(res.all_until);
        if (until > Date.now()) rows.append(siteRow("Every site, until " + whenWords(until), "*"));
        for (const s of res.sites || []) {
          const at = ms(s.at);
          rows.append(siteRow(s.host + (at ? ", allowed " + dayWords(at) : ""), s.host));
        }
        if (!rows.childNodes.length) rows.append(el("p", "sp-hint", "No sites yet. An agent asks you in the chat first."));
      }
      box.dataset.ready = "1";
    }

    return { el: box, ready: refresh() };
  }

  /** Where sites people post on have their login page. */
  const LOGIN_PAGES = new Map([
    ["x.com", "https://x.com/i/flow/login"],
    ["twitter.com", "https://x.com/i/flow/login"],
    ["linkedin.com", "https://www.linkedin.com/login"],
    ["reddit.com", "https://www.reddit.com/login/"],
    ["instagram.com", "https://www.instagram.com/accounts/login/"],
    ["facebook.com", "https://www.facebook.com/login"],
    ["discord.com", "https://discord.com/login"],
  ]);

  /** The address of the login page for what the person typed, or "" when they have to give it. */
  function loginPage(typed) {
    const text = typed.trim();
    const bare = text.replace(/^https?:\/\//i, "").replace(/^www\./i, "").replace(/\/+$/, "").toLowerCase();
    return LOGIN_PAGES.get(bare) || (bare.indexOf("/") > 0 ? text : "");
  }

  /** Logins agents can use and never see. The name and the password are typed into a box of
   *  Windows' own that Ducky's window opens: neither ever reaches this page. */
  function duckyLoginsPart({ say }) {
    const box = part("Logins for your duckies", "ducky-logins");
    const rows = el("div");
    const form = el("div", "sp-field");
    const site = el("input", "sp-input");
    box.hidden = true;
    site.type = "text";
    site.placeholder = "x.com, or the address of a site's login page";
    site.setAttribute("aria-label", "Site to save a login for");
    const add = button("Add a login", save);
    form.append(site, add);
    box.append(
      el("p", "sp-hint", "A ducky you ask can sign in with these, in a window of its own. It never sees the password: " +
        "Windows asks you for it, and Ducky types it on that site only."),
      rows, form,
      el("p", "sp-hint", "Kept encrypted on this PC for your Windows user. Best an account made for your duckies, not your own."));

    function loginRow(text, id) {
      return lineWith(text, "Remove", async (b) => {
        b.disabled = true;
        const res = await askLogins("account_remove", id);
        if (res.ok) {
          say("");
          return refresh();
        }
        b.disabled = false;
        if (res.error !== "cancelled") say("That login couldn't be removed: " + (res.error || "no answer"));
      });
    }

    async function refresh() {
      const res = await askLogins("accounts");
      box.hidden = missing(res) || /unknown action/i.test(String(res.error)); // an app without them
      rows.replaceChildren();
      if (!box.hidden) {
        if (res.ok === false) {
          rows.append(el("p", "sp-hint", res.error || "Ducky can't list the logins right now."), loginRow("Every saved login", "*"));
        } else {
          for (const a of res.accounts || []) rows.append(loginRow(a.site + ", " + a.user, a.id));
          if (!rows.childNodes.length) rows.append(el("p", "sp-hint", "None yet."));
        }
      }
      box.dataset.ready = "1";
    }

    async function save() {
      if (add.disabled) return;
      const address = loginPage(site.value);
      if (!address) return say("Paste the address of that site's login page, starting with https://.");
      say("");
      add.disabled = true;
      const res = await askLogins("account_add", address);
      add.disabled = false;
      if (!res.ok) return res.error === "cancelled" ? undefined : say(res.error || "The login wasn't saved.");
      site.value = "";
      say("Saved. Your duckies can sign in there now.");
      return refresh();
    }

    site.addEventListener("keydown", (e) => { if (e.key === "Enter") save(); });
    return { el: box, ready: refresh() };
  }

  /* ── Privacy: the blocker, and what the Browser keeps ── */

  const CLEARED = {
    cache: "Cache cleared.",
    cookies: "Cookies cleared. Sites will ask you to sign in again.",
    all: "All browsing data cleared.",
  };
  let clearing = false;

  /** Before 1.0.58 the Browser had profiles, each with logins of its own. Those stay on this PC
   *  until the person deletes them here. */
  function drawOldLogins(on, box) {
    const rows = el("div");
    rows.dataset.part = "old-logins";
    box.append(rows);

    async function refresh() {
      let old = [];
      try {
        old = (await askBoot("profile", { op: "old" })).profiles || [];
      } catch (_) {
        // Can't be read yet: the row comes with the next look at this page.
      }
      rows.replaceChildren(...old.map((p) => lineWith("Logins of an old profile (" + (p.name || "no name") + ")", "Delete", async (b) => {
        b.disabled = true;
        try {
          await askBoot("profile", { op: "remove", id: p.id });
        } catch (err) {
          b.disabled = false;
          return on.say(err.message === "cancelled" ? "Nothing was deleted." : "These logins couldn't be deleted: " + err.message);
        }
        on.say("The logins of " + (p.name || "the old profile") + " were deleted.");
        return refresh();
      }, "danger")));
    }
    refresh();
  }

  function drawPrivacy(on) {
    drawShield(on);
    const box = part("What the Browser keeps", "data");
    const disk = el("p", "sp-hint");
    disk.id = "sp-disk";
    const actions = el("div", "sp-actions");
    for (const [kind, label] of [["cache", "Clear cache"], ["cookies", "Clear cookies"], ["all", "Clear all"]]) {
      const b = button(label, () => clearData(kind, on.say, size), kind === "all" ? "danger" : "");
      b.dataset.clear = kind;
      actions.append(b);
    }
    box.append(disk, el("p", "sp-hint", "Clear all takes the cache, the cookies and the history."), actions);
    drawOldLogins(on, box);
    on.box.append(box);

    /** 0: the app has only just begun to count, so ask once more in a moment. */
    async function size(again = true) {
      const mb = (await app("browser_runtime_info")).disk_mb;
      disk.textContent = mb > 0 ? "The Browser keeps about " + mb + " MB on this PC." : "";
      if (mb === 0 && again) setTimeout(() => { if (view === on) size(false); }, 1500);
    }
    size();
  }

  function drawShield(on) {
    const box = part("Ads and trackers", "shield");
    const rows = el("div");
    box.append(el("p", "sp-hint", "The Browser blocks ads and trackers on every site. " +
      "If a site doesn't work right, turn it off there: the Browser's menu, Block ads here."), rows);
    on.box.append(box);

    function paint() {
      rows.replaceChildren(...shieldOff.map((site) => lineWith("Off on " + site, "Block again", (b) => blockAgain(site, b))));
      if (!shieldOff.length) rows.append(el("p", "sp-hint", "It is on everywhere."));
    }

    async function blockAgain(site, b) {
      b.disabled = true;
      try {
        // The whole saved list comes back, with what other Browser windows turned off.
        const saved = await askBoot("shield", { site, off: false });
        setShield(Array.isArray(saved.off) ? saved.off : shieldOff.filter((h) => h !== site));
      } catch (err) {
        b.disabled = false;
        return on.say("This choice couldn't be saved: " + err.message);
      }
      paint();
      on.say("Ads and trackers are blocked on " + site + " again. A page open there changes when it loads again.");
      // The list is for the whole Browser and goes out without a page, as at the start.
      call("browser.command", { tab: "", command: "shield", off: shieldOff }).catch(() => {});
    }
    on.onShield = paint;
    paint();
  }

  /** The app clears through a page that is up. With none in this window an empty one stands in;
   *  the answer closes it again. */
  async function standIn() {
    if (tabs.some((t) => !t.asleep && !/^ducky:/i.test(t.url) && t.state && t.state.ready)) return () => {};
    let up;
    const ready = new Promise((done) => { up = done; });
    const heard = (ev) => {
      const push = ev.data && ev.data.channel === CHANNEL && ev.data.event;
      if (push && push.type === "browser_pane_state" && push.ready && subOf(push.pane_id) === CLEAR_TAB) up();
    };
    window.addEventListener("message", heard);
    try {
      const state = await call("browser.open", { tab: CLEAR_TAB, url: "about:blank" });
      if (state && state.ready) up();
      await Promise.race([ready, new Promise((done) => setTimeout(done, CLEAR_WAIT_MS))]);
    } catch (_) {
      // The app then says itself why it can't clear.
    }
    window.removeEventListener("message", heard);
    return () => call("browser.close", { tab: CLEAR_TAB }).catch(() => {});
  }

  /** The app asks the person itself before cookies or everything go. */
  async function clearData(kind, say, size) {
    if (clearing) return;
    clearing = true;
    say("Clearing…");
    let res;
    try {
      const close = await standIn();
      res = await app("browser_clear_browsing_data", kind);
      close();
    } finally {
      clearing = false;
    }
    if (missing(res)) return say("This version of Ducky can't clear browsing data.");
    if (!res.ok) {
      const error = res.error || "Ducky didn't answer";
      return say(error === "cancelled" ? "Nothing was cleared." : "Couldn't clear: " + error);
    }
    size();
    if (kind === "all") {
      try {
        await askBoot("clear-history");
      } catch (err) {
        return say("Browsing data cleared, but history couldn't be: " + err.message);
      }
    }
    say(CLEARED[kind]);
  }

  /* ── New tab and search ── */

  function field(label, control) {
    const row = el("label", "sp-field");
    row.append(el("span", "", label), control);
    return row;
  }

  /** One of a few, in a list. `save` keeps the pick; when it can't, the one before comes back.
   *  No <label> around it: a press on a row would open the list again. */
  function pickField(id, label, options, value, save) {
    let kept = value;
    const list = DuckyKit.dropdown({ label, options: options.map(([v, words]) => ({ value: v, label: words })), value,
      onChange: async (v) => {
        if (await save(v)) kept = v;
        else list.set(kept);
      } });
    list.el.id = id;
    const row = el("div", "sp-field");
    row.append(el("span", "", label), list.el);
    return row;
  }

  function drawSearch(on) {
    const text = (id) => (typeof settings[id] === "string" ? settings[id].trim() : "");
    const box = part("", "search");
    const home = el("input", "sp-input");
    home.id = "sp-home";
    home.type = "text";
    home.spellcheck = false;
    home.value = text("homepage") || HOMEPAGE_DEFAULT;
    keepText(home, on, (value) => {
      if (!value) home.value = HOMEPAGE_DEFAULT;
      return keep("homepage", value || HOMEPAGE_DEFAULT, on.say);
    });

    const custom = el("input", "sp-input");
    custom.id = "sp-custom";
    custom.type = "text";
    custom.spellcheck = false;
    custom.placeholder = "https://example.com/search?q=%s";
    custom.value = text("searchCustom");
    const customRow = field("Search URL (use %s)", custom);
    const showCustom = (engine) => { customRow.hidden = engine !== "custom"; };
    const engineNow = text("searchEngine") || "duckduckgo";
    keepText(custom, on, async (value) => {
      const kept = await keep("searchCustom", value, on.say);
      if (kept && value && !value.includes("%s")) on.say("Put %s where your words go. Until then DuckDuckGo searches.");
      return kept;
    });
    showCustom(engineNow);
    const engine = pickField("sp-engine", "Search engine",
      [["duckduckgo", "DuckDuckGo"], ["google", "Google"], ["bing", "Bing"], ["custom", "Custom URL template"]], engineNow,
      async (value) => {
        const kept = await keep("searchEngine", value, on.say);
        if (kept) showCustom(value);
        return kept;
      });

    const hours = settings.sleepAfter === 4 || settings.sleepAfter === 0 ? settings.sleepAfter : 1;
    const sleep = pickField("sp-sleep", "Unload pages I haven't used for", [["1", "1 hour"], ["4", "4 hours"], ["0", "Never"]],
      String(hours), (value) => keep("sleepAfter", Number(value), on.say));

    box.append(field("New tab page", home), engine, customRow, sleep);
    on.box.append(box);
  }

  /* ── History ── */

  function drawHistory(on) {
    const box = part("", "history");
    const list = el("div", "sp-visits");
    box.append(list, button("Clear history", async (b) => {
      b.disabled = true;
      try {
        await askBoot("clear-history");
        paint([]);
        on.say("History cleared.");
      } catch (err) {
        on.say("History couldn't be cleared: " + err.message);
      }
      b.disabled = false;
    }));
    on.box.append(box);

    function paint(rows, why) {
      list.replaceChildren(...rows.slice(0, HISTORY_SHOWN).map((h) => {
        const row = el("button", "sp-visit");
        row.type = "button";
        row.append(el("span", "", h.title || h.url), el("span", "sp-visit-url", h.url));
        row.addEventListener("click", () => openTab(h.url));
        return row;
      }));
      if (!rows.length) list.append(el("p", "sp-hint", why || "No history yet."));
    }
    askBoot("history").then((d) => paint(Array.isArray(d.rows) ? d.rows : []),
      (err) => paint([], "History can't be read yet: " + err.message));
  }

  /* ── About ── */

  function facts(box, rows) {
    for (const [name, label, value] of rows) {
      if (!value) continue;
      const row = el("div", "sp-kv");
      row.dataset.fact = name;
      row.append(el("span", "", label), el("strong", "", String(value)));
      box.append(row);
    }
  }

  /** The web page of this window that was on screen last: what "this site" means here. */
  function lastWebPage() {
    return tabs.filter((t) => !t.asleep && /^https?:/i.test(t.url)).sort((a, b) => (b.shownAt || 0) - (a.shownAt || 0))[0];
  }

  function drawAbout(on) {
    const engine = part("Security and engine", "engine");
    const site = part("This site", "site");
    engine.hidden = true; // until the app says what it is
    on.box.append(engine, site);

    app("browser_runtime_info").then((res) => {
      if (res.ok === false) return;
      const major = res.chrome_major ? "Chromium " + res.chrome_major : "";
      facts(engine, [["engine", "Engine", res.engine],
        ["version", "Version", [major, res.browser_version].filter(Boolean).join(" · ")]]);
      if (res.newer_engine) {
        const newer = el("p", "sp-note", "A newer browser engine is ready. Close the Browser's pages to use it.");
        newer.id = "sp-newer";
        engine.append(newer);
      }
      const list = el("ul", "sp-list");
      list.append(...(Array.isArray(res.protections) ? res.protections : []).map((line) => el("li", "", String(line))));
      engine.append(list,
        el("p", "sp-mono", res.user_data_dir ? "Folder: " + res.user_data_dir : ""),
        el("p", "sp-mono", res.user_agent ? "User agent: " + res.user_agent : ""));
      engine.hidden = false;
    });

    const web = lastWebPage();
    (web ? app("browser_site_security", myTab + "::" + web.id) : Promise.resolve({})).then((res) => {
      const s = res.site || {};
      facts(site, [["status", "Status", s.headline || "No page is open."], ["certificate", "Certificate", s.certificate],
        ["host", "Host", s.host || s.url],
        ["cookies", "Cookies", typeof s.cookie_count === "number"
          ? s.cookie_count + " cookie" + (s.cookie_count === 1 ? "" : "s") : ""]]);
      site.append(el("p", "sp-hint", s.detail || ""));
    });
  }
})();
