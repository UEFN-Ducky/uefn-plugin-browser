/**
 * Browser plugin shell.boot — the header button drops down the Browser windows; Settings popup
 * (toolbar gear). Each window is a Browser editor tab (`plugin:browser:browser`, `…~<id>`) with
 * its page tabs inside (ui/index.html tab strip). This script keeps what is saved: each window's
 * pages, so a closed window or a restart brings them back.
 */
(function () {
  "use strict";

  var PLUGIN_ID = "browser";
  var PANEL_ID = "browser";
  var TAB_PREFIX = "plugin:browser:browser";
  var HOMEPAGE_DEFAULT = "https://uefnducky.org";
  var HOMEPAGE_LEGACY = "https://duckduckgo.com";
  var HISTORY_MAX = 200;
  /** Closed windows kept in the list; the oldest beyond this are forgotten. */
  var CLOSED_MAX = 20;
  /** Messages between this script and the Browser's pages. */
  var CHANNEL = "browser-plugin-boot";
  var PAGE_PATH = /^\/plugin-ui\/(~[0-9a-f]{32}\/)?browser\/ui\/index\.html$/;

  var host = window.__duckyPluginHost && window.__duckyPluginHost.forPlugin
    ? window.__duckyPluginHost.forPlugin(PLUGIN_ID)
    : null;

  var settingsEl = null;
  var searchChoice = null;
  var searchEngineValue = "duckduckgo";

  var SEARCH_OPTIONS = [
    { value: "duckduckgo", label: "DuckDuckGo" },
    { value: "google", label: "Google" },
    { value: "bing", label: "Bing" },
    { value: "custom", label: "Custom URL template" },
  ];

  function prefs() {
    return (host && host.prefs && host.prefs.get()) || {};
  }

  function setPrefs(patch) {
    if (host && host.prefs) host.prefs.set(patch);
  }

  function homepage() {
    var v = prefs().homepage;
    if (typeof v !== "string" || !v.trim()) return HOMEPAGE_DEFAULT;
    var t = v.trim().replace(/\/+$/, "");
    if (t === HOMEPAGE_LEGACY || t === "http://duckduckgo.com") {
      setPrefs({ homepage: HOMEPAGE_DEFAULT });
      return HOMEPAGE_DEFAULT;
    }
    return t || HOMEPAGE_DEFAULT;
  }

  function api() {
    var a = window.pywebview && window.pywebview.api;
    return a && typeof a.browser_pane_list === "function" ? a : null;
  }

  function isBrowserHeaderBtn(el) {
    if (!el || !el.closest) return null;
    var btn = el.closest(".plugin-header-btn");
    if (!btn) return null;
    var label = (btn.getAttribute("aria-label") || btn.getAttribute("title") || "").toLowerCase();
    if (label.indexOf("browser") >= 0 || label.indexOf("web browser") >= 0) return btn;
    return null;
  }

  function findTrigger() {
    var buttons = document.querySelectorAll(".plugin-header-btn");
    for (var i = 0; i < buttons.length; i++) {
      if (isBrowserHeaderBtn(buttons[i])) return buttons[i];
    }
    return null;
  }

  function listTabIds() {
    var nodes = document.querySelectorAll('[data-tab-id^="' + TAB_PREFIX + '"]');
    var ids = [];
    for (var i = 0; i < nodes.length; i++) {
      var id = nodes[i].getAttribute("data-tab-id");
      if (id && ids.indexOf(id) < 0) ids.push(id);
    }
    return ids;
  }

  function activateTab(tabId) {
    var el = document.querySelector('[data-tab-id="' + cssEscape(tabId) + '"]');
    if (el) el.click();
  }

  function cssEscape(s) {
    if (window.CSS && CSS.escape) return CSS.escape(s);
    return String(s).replace(/["\\]/g, "\\$&");
  }

  /** Show the Browser tab, opening it when it isn't open. New pages are tabs inside it. */
  function openBrowser() {
    var ids = listTabIds();
    if (ids.length) {
      activateTab(ids[0]);
      return;
    }
    if (typeof window.__duckyOpenPluginUiTab === "function") {
      window.__duckyOpenPluginUiTab(PLUGIN_ID, PANEL_ID);
      return;
    }
    // Pre-helper hosts: let the button's own panel action run once.
    var btn = findTrigger();
    if (btn) {
      passThrough = true;
      try {
        btn.click();
      } finally {
        passThrough = false;
      }
    }
  }

  var gone = false; // cleaned up: a newer copy of this script listens now

  function onPush(ev) {
    if (ev.type === "duckyos_account_changed") accountChanged(ev.account);
    if (ev.type === "browser_pane_state" && ev.pane_id) noteVisit(ev);
  }

  function wrapPanelPush() {
    var prev = window.__uefnPanelPush;
    if (prev && prev.__browserBoot === onPush) return;
    function fan(ev) {
      try {
        if (ev && !gone) onPush(ev);
      } catch (err) {
        console.warn("[browser] event", err);
      }
      if (typeof prev === "function") prev(ev);
    }
    fan.__browserBoot = onPush;
    window.__uefnPanelPush = fan;
  }

  /* ── What is saved ─────────────────────────────────────────────────────── */

  // Documents in the app's plugin cache: sealed for the signed-in account, on this PC only. The
  // prefs can't hold them (the app refuses a list or an object there: until 1.0.53 nothing came
  // back after a restart). Only this script reads or writes them; the pages ask it.
  //   windows {v, windows: {<tab id>: {tabs: [{id, url, title}], active, at}}}
  //   history {v, rows: [{url, title, at}]}, newest first
  //   shield {v, off: [site]}: where the ad and tracker blocker is off

  /** One of the app's cache calls. Rejects when the app refuses it or doesn't answer. */
  function cacheCall(name, key, data) {
    var a = window.pywebview && window.pywebview.api;
    if (!a || typeof a[name] !== "function") return Promise.reject(new Error("Ducky is still starting"));
    return Promise.race([
      data ? a[name](PLUGIN_ID, key, data) : a[name](PLUGIN_ID, key),
      new Promise(function (_, no) {
        setTimeout(function () { no(new Error("Ducky didn't answer")); }, 10000);
      }),
    ]).then(function (res) {
      if (!res || res.ok !== true) throw new Error((res && res.error) || "Ducky refused it");
      return res.data || {};
    });
  }

  /** A saved document ({} when there is none). After a start the account's data can stay locked
   *  for a while, and the app then answers {} as if nothing was saved: an empty answer counts
   *  only once the app can write too, or that "nothing" would replace the person's tabs. */
  function readDoc(key) {
    return cacheCall("plugin_cache_get", key).then(function (doc) {
      if (doc.v) return doc;
      return cacheCall("plugin_cache_set", "check", { v: 1 }).then(function () {
        return cacheCall("plugin_cache_get", key);
      });
    });
  }

  var queue = Promise.resolve();
  /** Counts account switches: a change made for one account is never saved for the next. */
  var era = 0;

  /** Run `job` on a document once nobody else is saving it. A pop-out Ducky window runs this
   *  script too: without a turn each, one would drop what the other just saved. */
  function inTurn(key, job) {
    if (navigator.locks) return navigator.locks.request("browser-" + key, job);
    queue = queue.then(job, job);
    return queue;
  }

  /** Read a document, let `change` make the new one, save it. */
  function changeDoc(key, change) {
    var mine = era;
    return inTurn(key, function () {
      return readDoc(key).then(function (doc) {
        if (mine !== era) throw new Error("the account changed");
        var next = Object.assign({ v: 1 }, change(doc));
        return cacheCall("plugin_cache_set", key, next).then(function () { return next; });
      });
    });
  }

  /** Runs `save` a moment after a change, once for many: at most every 2 s, sooner when `now`,
   *  never two at once (a failed one would come back over the newer). A failed save is tried
   *  again, later each time; `told` hears of it ("": saved again). */
  function saver(save, told) {
    var timer = 0, due = 0, free = 0, fails = 0;
    var busy = false, again = false;
    function run() {
      timer = 0;
      again = busy;
      if (busy) return;
      busy = true;
      free = Date.now() + 2000;
      Promise.resolve().then(save).then(function () {
        if (fails > 1) told("");
        fails = 0;
      }, function (err) {
        fails += 1;
        again = true;
        free = Date.now() + Math.min(2000 * fails, 60000);
        if (fails > 1) told(String((err && err.message) || err));
      }).then(function () {
        busy = false;
        if (again) soon(0);
        again = false;
      });
    }
    function soon(ms, now) {
      var at = now ? Date.now() : Math.max(Date.now() + ms, free);
      if (timer && due <= at) return;
      clearTimeout(timer);
      due = at;
      timer = setTimeout(run, at - Date.now());
    }
    return soon;
  }

  var windows = {};   // as last read or saved
  var unsaved = {};   // tab id -> its newest state, or null to forget it
  var wanted = {};    // tab id -> the page to show when that closed window opens again
  var moved = {};     // tab id -> when its pages last changed

  function keepWindows(doc) {
    windows = doc.windows || {};
  }

  function readWindows() {
    return inTurn("windows", function () { return readDoc("windows"); }).then(keepWindows);
  }

  /** The windows with `now`'s changes in, and the oldest closed ones beyond CLOSED_MAX gone. */
  function withChanges(old, now) {
    var all = Object.assign({}, old, now);
    var open = listTabIds();
    var closed = Object.keys(all).filter(function (tab) {
      if (!all[tab]) delete all[tab];
      return all[tab] && open.indexOf(tab) < 0;
    });
    closed.sort(function (a, b) { return all[b].at - all[a].at; });
    closed.slice(CLOSED_MAX).forEach(function (tab) { delete all[tab]; });
    return all;
  }

  var saveWindowsSoon = saver(function () {
    var now = unsaved;
    var mine = era;
    unsaved = {};
    if (!Object.keys(now).length) return Promise.resolve();
    windows = withChanges(windows, now); // what the list shows while it is being saved
    return changeDoc("windows", function (doc) {
      return { windows: withChanges(doc.windows, now) };
    }).then(keepWindows, function (err) {
      if (mine !== era) return;
      unsaved = Object.assign(now, unsaved);  // a newer change of the same window wins
      throw err;
    });
  }, function (error) {
    tell({ type: "save-error", error: error });
  });

  /** What a window shows, to compare two states: with or without its pages' titles. */
  function shape(w, titles) {
    return w && JSON.stringify([w.active, w.tabs.map(function (t) { return [t.id, t.url, titles ? t.title : 0]; })]);
  }

  /** A Browser page told what it has open now (null: its last page was closed). */
  function noteWindow(tab, value) {
    var was = (tab in unsaved ? unsaved[tab] : windows[tab]) || null;
    if (shape(was, true) === shape(value, true)) return;
    unsaved[tab] = value && { tabs: value.tabs, active: value.active, at: Date.now() };
    if (shape(was) !== shape(value)) moved[tab] = Date.now();
    // A new page's title comes a moment after its address. Later a title alone can wait: some
    // pages count or blink in it all day.
    saveWindowsSoon(Date.now() - (moved[tab] || 0) < 10000 ? 500 : 15000, !value);
  }

  var visits = [];    // not saved yet, oldest first
  var seen = {};      // pane id -> the visit it is on
  var cleared = 0;    // goes up when history is cleared: a save that fails after it stays gone

  /** History with `now` added. A `late` title belongs to a visit already there. */
  function withVisits(rows, now) {
    rows = (rows || []).slice();
    now.forEach(function (v) {
      var i = rows.findIndex(function (r) { return r.url === v.url; });
      if (v.late && i < 0) return; // cleared meanwhile
      var row = { url: v.url, title: v.title || v.url, at: v.late ? rows[i].at : v.at };
      if (i >= 0) rows.splice(i, 1);
      rows.splice(v.late ? i : 0, 0, row);
    });
    return rows.slice(0, HISTORY_MAX);
  }

  var saveHistorySoon = saver(function () {
    var now = visits;
    var mine = cleared;
    visits = [];
    if (!now.length) return Promise.resolve();
    return changeDoc("history", function (doc) {
      return { rows: withVisits(doc.rows, now) };
    }).catch(function (err) {
      if (mine !== cleared) return;
      visits = now.concat(visits).slice(-HISTORY_MAX);
      throw err;
    });
  }, function () {});

  /** One visit per page: when it finished loading at a new address (a page load sends six
   *  events). Its title may come after that; one that keeps changing it is not followed. */
  function noteVisit(ev) {
    if (ev.loading || ev.private || !/^https?:\/\//i.test(ev.url || "") || ev.url.length > 4000) return;
    if (/^https?:\/\/(127\.0\.0\.1|localhost|\[::1\])(:|\/|$)/i.test(ev.url) || ev.url.indexOf("/plugin-ui/") >= 0) return;
    var was = seen[ev.pane_id] || {};
    var late = was.url === ev.url;
    var title = String(ev.title || "").slice(0, 200);
    if (late && (was.title === title || Date.now() - was.at > 10000)) return;
    seen[ev.pane_id] = { url: ev.url, title: title, at: late ? was.at : Date.now() };
    visits.push({ url: ev.url, title: title, at: Date.now(), late: late });
    saveHistorySoon(2000);
  }

  function readHistory() {
    return readDoc("history").then(function (doc) { return withVisits(doc.rows, visits); });
  }

  function clearHistory() {
    visits = [];
    cleared += 1;
    return changeDoc("history", function () { return { rows: [] }; });
  }

  /** The Browser's own pages in this window, never another plugin's with a lookalike path. */
  function pages() {
    return Array.prototype.filter.call(document.querySelectorAll("iframe"), function (f) {
      try {
        return PAGE_PATH.test(new URL(f.getAttribute("src") || "", window.location.href).pathname);
      } catch (_) {
        return false;
      }
    });
  }

  function tell(msg) {
    pages().forEach(function (f) {
      f.contentWindow.postMessage(Object.assign({ channel: CHANNEL }, msg), "*");
    });
  }

  /** The app keeps the signed-in account's name here ("" signed out). */
  function accountNow() {
    try {
      return localStorage.getItem("uefn-plugin-ui-prefs:account");
    } catch (_) {
      return null;
    }
  }

  var account = null; // the one the last account event named

  /** Someone signed in, out or switched: their own windows from now on. Pages opened while
   *  nobody was signed in stay on screen; another account's close. */
  function accountChanged(now) {
    if (typeof now !== "string" || now === account) return;
    var was = account === null ? accountNow() : account; // the app writes the new name after this
    account = now;
    era += 1;
    cleared += 1;
    unsaved = {};
    windows = {};
    visits = [];
    tell({ type: "account", keep: was === "" });
  }

  /* ── Windows: the header button's list ─────────────────────────────────── */

  var menuEl = null;
  var menuNote = "";

  /** Every window: the open ones and the saved ones, newest first. */
  function browserWindows() {
    var all = Object.assign({}, windows, unsaved);
    var open = listTabIds();
    var out = [];
    Object.keys(all).forEach(function (tab) {
      var v = all[tab];
      if (tab.indexOf(TAB_PREFIX) !== 0 || !v || !Array.isArray(v.tabs) || !v.tabs.length) return;
      out.push({ tab: tab, tabs: v.tabs, active: v.active, at: +v.at || 0, open: open.indexOf(tab) >= 0 });
    });
    open.forEach(function (tab) {
      if (!out.some(function (w) { return w.tab === tab; })) out.push({ tab: tab, tabs: [], at: Date.now(), open: true });
    });
    out.sort(function (a, b) { return (b.open - a.open) || (b.at - a.at); });
    var closed = out.filter(function (w) { return !w.open; });
    return out.filter(function (w) { return w.open || closed.indexOf(w) < CLOSED_MAX; });
  }

  function hostOf(url) {
    try {
      return new URL(url).hostname.replace(/^www\./, "");
    } catch (_) {
      return url || "";
    }
  }

  function pageName(t) {
    return (t && (t.title || hostOf(t.url))) || "New tab";
  }

  function instanceOf(tab) {
    var i = tab.indexOf("~");
    return i >= 0 ? tab.slice(i + 1) : "";
  }

  /** Open a window's editor tab under its own id (its page restores what it saved). */
  function openWindow(tab) {
    var inst = instanceOf(tab);
    if (typeof window.__duckyOpenPluginUiTab === "function") {
      window.__duckyOpenPluginUiTab(PLUGIN_ID, PANEL_ID, undefined, inst ? { instance: inst } : undefined);
    } else {
      openBrowser();
    }
  }

  /** Show a window, on page tab `sub` when given. */
  function showWindow(tab, sub) {
    closeMenu();
    if (listTabIds().indexOf(tab) >= 0) {
      activateTab(tab);
      if (sub && typeof window.__uefnPanelPush === "function") {
        window.__uefnPanelPush({ type: "browser_tab_command", pane_id: tab + "::" + sub, action: "switch", tab: sub });
      }
      return;
    }
    if (sub) wanted[tab] = sub;
    openWindow(tab);
  }

  function newWindow() {
    closeMenu();
    openWindow(TAB_PREFIX + "~" + Math.random().toString(36).slice(2, 8));
  }

  function menuRow(cls, text, onPick) {
    var row = document.createElement("button");
    row.type = "button";
    row.className = "browser-win-row " + cls;
    var label = document.createElement("span");
    label.className = "browser-win-label";
    label.textContent = text;
    row.title = text;
    row.appendChild(label);
    row.addEventListener("click", function (e) {
      e.stopPropagation();
      onPick();
    });
    return row;
  }

  function openMenuAt(btn) {
    closeMenu();
    ensureSettingsCss();
    var wins = browserWindows();
    // menu-pop: the app cuts it out of the native pages under it.
    menuEl = document.createElement("div");
    menuEl.className = "menu-pop browser-win-menu no-drag";
    menuEl.setAttribute("role", "menu");
    if (menuNote) {
      var note = document.createElement("p");
      note.className = "browser-win-note";
      note.textContent = menuNote;
      menuEl.appendChild(note);
    }
    wins.forEach(function (w, i) {
      var active = w.tabs.filter(function (t) { return t.id === w.active; })[0] || w.tabs[0];
      var name = w.tabs.length ? pageName(active) : "Browser";
      var head = menuRow("browser-win-head" + (w.open ? " is-open" : ""), name, function () {
        showWindow(w.tab, "");
      });
      head.setAttribute("data-win", w.tab);
      var count = document.createElement("span");
      count.className = "browser-win-count";
      count.textContent = w.open ? (w.tabs.length > 1 ? w.tabs.length + " tabs" : "open") : "closed";
      head.appendChild(count);
      if (!w.open) {
        var forget = document.createElement("span");
        forget.className = "browser-win-forget";
        forget.setAttribute("role", "button");
        forget.setAttribute("aria-label", "Forget this window");
        forget.textContent = "×";
        forget.addEventListener("click", function (e) {
          e.stopPropagation();
          noteWindow(w.tab, null);
          openMenuAt(btn);
        });
        head.appendChild(forget);
      }
      if (i) menuEl.appendChild(document.createElement("hr"));
      menuEl.appendChild(head);
      w.tabs.forEach(function (t) {
        var row = menuRow("browser-win-page" + (t.id === w.active ? " is-active" : ""), pageName(t), function () {
          showWindow(w.tab, t.id);
        });
        row.setAttribute("data-page", t.id);
        menuEl.appendChild(row);
      });
    });
    if (wins.length) menuEl.appendChild(document.createElement("hr"));
    menuEl.appendChild(menuRow("browser-win-new", "+ New browser window", newWindow));
    var r = btn.getBoundingClientRect();
    menuEl.style.top = Math.round(r.bottom + 4) + "px";
    menuEl.style.left = Math.round(Math.max(8, Math.min(r.left, window.innerWidth - 300))) + "px";
    document.body.appendChild(menuEl);
    setTimeout(function () {
      document.addEventListener("mousedown", onMenuOutside, true);
    }, 0);
  }

  function onMenuOutside(e) {
    if (menuEl && !menuEl.contains(e.target) && !isBrowserHeaderBtn(e.target)) closeMenu();
  }

  function closeMenu() {
    document.removeEventListener("mousedown", onMenuOutside, true);
    if (menuEl) menuEl.remove();
    menuEl = null;
  }

  // The header button drops down the windows (straight to the Browser when there is none);
  // Settings is the gear in the toolbar.
  var passThrough = false;
  var opening = false;
  function onTriggerClick(e) {
    if (passThrough) return;
    var btn = isBrowserHeaderBtn(e.target);
    if (!btn) return;
    e.preventDefault();
    e.stopPropagation();
    e.stopImmediatePropagation();
    wrapPanelPush();
    if (menuEl) return closeMenu();
    if (opening) return;
    opening = true;
    // Read again (another Ducky window may have changed them), but the list never waits long.
    Promise.race([
      readWindows().then(function () {
        return "";
      }, function (err) {
        return "Saved windows can't be read yet: " + err.message;
      }),
      new Promise(function (yes) { setTimeout(function () { yes(""); }, 1000); }),
    ]).then(function (note) {
      opening = false;
      menuNote = note;
      if (!note && !browserWindows().length) return openBrowser();
      openMenuAt(btn);
    });
  }

  function onKey(e) {
    if (e.key !== "Escape") return;
    if (menuEl) closeMenu();
    if (settingsEl || document.querySelector(".browser-settings-overlay")) forceCloseSettings();
  }

  /* ── Settings popup ───────────────────────────────────────────────── */

  function setBrowserCover(on) {
    if (typeof window.__duckySetBrowserUiCover === "function") {
      window.__duckySetBrowserUiCover(!!on);
      return;
    }
    // Fallback (pre-cover host): hide panes only; tab RAF restores when cover lifts.
    if (!on) return;
    var a = api();
    if (!a || typeof a.browser_pane_list !== "function") return;
    Promise.resolve(a.browser_pane_list())
      .then(function (res) {
        (res && res.panes ? res.panes : []).forEach(function (p) {
          if (!p || !p.pane_id || typeof a.browser_pane_set_bounds !== "function") return;
          a.browser_pane_set_bounds(p.pane_id, 0, 0, 0, 0, 0, 0, false);
        });
      })
      .catch(function () {});
  }

  function openSettings() {
    if (settingsEl) closeSettings();
    setBrowserCover(true);
    try {
      _openSettingsBody();
    } catch (err) {
      console.warn("[browser] settings open failed", err);
      forceCloseSettings();
    }
  }

  function _openSettingsBody() {
    var p = prefs();
    settingsEl = document.createElement("div");
    settingsEl.className = "browser-settings-overlay no-drag";
    settingsEl.innerHTML =
      '<div class="browser-settings-modal" role="dialog" aria-label="Browser settings">' +
      '<header class="browser-settings-head">' +
      "<h2>Browser settings</h2>" +
      '<button type="button" class="icon-btn browser-settings-close" aria-label="Close">×</button>' +
      "</header>" +
      '<div class="browser-settings-body">' +
      '<section class="browser-settings-section">' +
      "<h3>General</h3>" +
      '<label class="browser-settings-field"><span>Homepage</span>' +
      '<input type="text" id="bs-home" spellcheck="false" /></label>' +
      '<div class="browser-settings-field"><span>Search engine</span>' +
      '<div id="bs-search" class="browser-settings-choice"></div></div>' +
      '<label class="browser-settings-field browser-settings-custom" style="display:none"><span>Search URL (use %s)</span>' +
      '<input type="text" id="bs-search-custom" spellcheck="false" placeholder="https://example.com/search?q=%s" /></label>' +
      "</section>" +
      '<section class="browser-settings-section">' +
      "<h3>History</h3>" +
      '<div class="browser-settings-history" id="bs-history"></div>' +
      '<div class="browser-settings-actions">' +
      '<button type="button" class="browser-settings-btn" id="bs-clear-history">Clear history</button>' +
      "</div></section>" +
      '<section class="browser-settings-section">' +
      "<h3>Privacy &amp; data</h3>" +
      '<p class="browser-settings-hint">Clears the in-app Chromium profile (WebView2). Prefer Clear while a Browser tab is open; never force-delete while the profile is locked.</p>' +
      '<div class="browser-settings-actions">' +
      '<button type="button" class="browser-settings-btn" id="bs-clear-cache">Clear cache</button>' +
      '<button type="button" class="browser-settings-btn" id="bs-clear-cookies">Clear cookies</button>' +
      '<button type="button" class="browser-settings-btn danger" id="bs-clear-all">Clear all browsing data</button>' +
      "</div>" +
      '<p class="browser-settings-status" id="bs-status"></p>' +
      "</section>" +
      '<section class="browser-settings-section">' +
      "<h3>Logins</h3>" +
      '<label class="browser-settings-check"><input type="checkbox" id="bs-keep-logins" /> Keep logins, locked with Windows Hello</label>' +
      '<p class="browser-settings-hint">Off: logins live in memory only and are gone when Ducky closes. On: logins are saved, and while Ducky is closed only your face, fingerprint or PIN unlocks them. Applies on next start.</p>' +
      "</section>" +
      '<section class="browser-settings-section">' +
      "<h3>AI / DevTools</h3>" +
      '<label class="browser-settings-check"><input type="checkbox" id="bs-cdp" /> Enable remote debugging (CDP)</label>' +
      '<p class="browser-settings-hint">Off by default so Cloudflare / “verify you are human” works like Chrome. Turn on only for chrome-devtools-mcp — applies on next start.</p>' +
      "</section>" +
      '<section class="browser-settings-section">' +
      "<h3>This site (like Chrome)</h3>" +
      '<div class="browser-settings-secure" id="bs-site">' +
      '<div class="browser-settings-kv"><span>Status</span><strong id="bs-site-status">…</strong></div>' +
      '<div class="browser-settings-kv"><span>Certificate</span><strong id="bs-site-cert">…</strong></div>' +
      '<div class="browser-settings-kv"><span>Host</span><strong id="bs-site-host">…</strong></div>' +
      '<div class="browser-settings-kv"><span>Cookies</span><strong id="bs-site-cookies">…</strong></div>' +
      "</div>" +
      '<p class="browser-settings-hint" id="bs-site-detail"></p>' +
      "</section>" +
      '<section class="browser-settings-section">' +
      "<h3>Security &amp; engine</h3>" +
      '<div class="browser-settings-secure" id="bs-secure">' +
      '<div class="browser-settings-kv"><span>Engine</span><strong id="bs-engine">…</strong></div>' +
      '<div class="browser-settings-kv"><span>Chrome / WebView2</span><strong id="bs-chrome">…</strong></div>' +
      '<div class="browser-settings-kv"><span>Host objects</span><strong>Disabled</strong></div>' +
      '<div class="browser-settings-kv"><span>WebMessage bridge</span><strong>Disabled</strong></div>' +
      '<div class="browser-settings-kv"><span>Bad TLS certs</span><strong>Cancelled (not auto-trusted)</strong></div>' +
      '<div class="browser-settings-kv"><span>App self-embed</span><strong>Blocked</strong></div>' +
      '<div class="browser-settings-kv"><span>Profile isolation</span><strong id="bs-iso">…</strong></div>' +
      "</div>" +
      '<p class="browser-settings-hint">Your system Chrome profile cannot be used here. WebView2 needs its own folder — pointing at Chrome’s User Data corrupts logins and freezes if Chrome is open.</p>' +
      '<ul class="browser-settings-prot" id="bs-prot"></ul>' +
      '<p class="browser-settings-mono" id="bs-profile">…</p>' +
      '<p class="browser-settings-mono" id="bs-ua" style="margin-top:6px"></p>' +
      "</section>" +
      "</div>" +
      '<footer class="browser-settings-foot">' +
      '<button type="button" class="browser-settings-btn primary" id="bs-save">Save</button>' +
      "</footer></div>";

    ensureSettingsCss();
    document.body.appendChild(settingsEl);

    var home = settingsEl.querySelector("#bs-home");
    var searchMount = settingsEl.querySelector("#bs-search");
    var custom = settingsEl.querySelector("#bs-search-custom");
    var customRow = settingsEl.querySelector(".browser-settings-custom");
    home.value = homepage();
    searchEngineValue =
      typeof p.searchEngine === "string" && p.searchEngine ? p.searchEngine : "duckduckgo";
    custom.value = typeof p.searchCustom === "string" ? p.searchCustom : "";
    customRow.style.display = searchEngineValue === "custom" ? "" : "none";
    var cdpEl = settingsEl.querySelector("#bs-cdp");
    if (cdpEl) cdpEl.checked = !!p.enableCdp;
    var keepEl = settingsEl.querySelector("#bs-keep-logins");
    if (keepEl) keepEl.checked = !!p.keepLogins;

    if (searchChoice) {
      try {
        searchChoice.unmount();
      } catch (_) {}
      searchChoice = null;
    }
    var mountFn =
      (host && host.mountChoiceDropdown) ||
      (window.__duckyPluginHost && window.__duckyPluginHost.mountChoiceDropdown);
    if (mountFn && searchMount) {
      searchChoice = mountFn(searchMount, {
        mode: "radio",
        value: searchEngineValue,
        options: SEARCH_OPTIONS,
        size: "compact",
        "aria-label": "Search engine",
        className: "browser-settings-search-choice",
        onChange: function (next) {
          searchEngineValue = String(next || "duckduckgo");
          customRow.style.display = searchEngineValue === "custom" ? "" : "none";
        },
      });
    } else if (searchMount) {
      // Fallback before host ships mountChoiceDropdown — still radio-styled list.
      searchMount.appendChild(buildFallbackChoice(searchEngineValue, function (next) {
        searchEngineValue = next;
        customRow.style.display = searchEngineValue === "custom" ? "" : "none";
      }));
    }

    readHistory().then(renderHistory, function (err) {
      renderHistory([], "History can't be read yet: " + err.message);
    });

    settingsEl.querySelector(".browser-settings-close").addEventListener("click", closeSettings);
    settingsEl.addEventListener("click", function (e) {
      if (e.target === settingsEl) closeSettings();
    });
    settingsEl.querySelector("#bs-save").addEventListener("click", function () {
      var cdp = settingsEl.querySelector("#bs-cdp");
      var keep = settingsEl.querySelector("#bs-keep-logins");
      setPrefs({
        keepLogins: !!(keep && keep.checked),
        homepage: home.value.trim() || HOMEPAGE_DEFAULT,
        searchEngine: searchEngineValue,
        searchCustom: custom.value.trim(),
        enableCdp: !!(cdp && cdp.checked),
      });
      closeSettings();
    });
    function historyCleared(err) {
      if (!err) renderHistory([]);
      setStatus(err ? "History couldn't be cleared: " + err.message : "History cleared.");
    }
    settingsEl.querySelector("#bs-clear-history").addEventListener("click", function () {
      clearHistory().then(function () { historyCleared(); }, historyCleared);
    });
    settingsEl.querySelector("#bs-clear-cache").addEventListener("click", function () {
      clearData("cache");
    });
    settingsEl.querySelector("#bs-clear-cookies").addEventListener("click", function () {
      clearData("cookies");
    });
    settingsEl.querySelector("#bs-clear-all").addEventListener("click", function () {
      clearHistory().then(function () { renderHistory([]); clearData("all"); }, historyCleared);
    });

    loadRuntimeInfo();
  }

  function renderHistory(history, why) {
    var box = settingsEl && settingsEl.querySelector("#bs-history");
    if (!box) return;
    box.innerHTML = "";
    if (!history.length) {
      box.innerHTML = '<p class="browser-settings-hint"></p>';
      box.firstChild.textContent = why || "No history yet.";
      return;
    }
    history.slice(0, 80).forEach(function (h) {
      var row = document.createElement("button");
      row.type = "button";
      row.className = "browser-settings-hist-row";
      row.innerHTML =
        '<span class="browser-settings-hist-title"></span>' +
        '<span class="browser-settings-hist-url"></span>';
      row.querySelector(".browser-settings-hist-title").textContent = h.title || h.url;
      row.querySelector(".browser-settings-hist-url").textContent = h.url;
      row.addEventListener("click", function () {
        closeSettings();
        if (typeof window.__uefnPanelPush === "function") {
          window.__uefnPanelPush({
            type: "browser_pane_new_window",
            pane_id: TAB_PREFIX,
            url: h.url,
          });
        }
      });
      box.appendChild(row);
    });
  }

  function setStatus(msg) {
    var el = settingsEl && settingsEl.querySelector("#bs-status");
    if (el) el.textContent = msg || "";
  }

  function clearData(kinds) {
    var a = api();
    setStatus("Clearing…");
    if (!a || typeof a.browser_clear_browsing_data !== "function") {
      setStatus("Clear unavailable — update the app for browser_clear_browsing_data.");
      return;
    }
    Promise.resolve(a.browser_clear_browsing_data(kinds))
      .then(function (res) {
        if (res && res.ok) setStatus("Cleared " + kinds + " (" + (res.via || "ok") + ").");
        else setStatus((res && res.error) || "Clear failed.");
      })
      .catch(function (err) {
        setStatus(String(err && err.message ? err.message : err));
      });
  }

  function loadRuntimeInfo() {
    var eng = settingsEl && settingsEl.querySelector("#bs-engine");
    var chrome = settingsEl && settingsEl.querySelector("#bs-chrome");
    var iso = settingsEl && settingsEl.querySelector("#bs-iso");
    var profile = settingsEl && settingsEl.querySelector("#bs-profile");
    var ua = settingsEl && settingsEl.querySelector("#bs-ua");
    var prot = settingsEl && settingsEl.querySelector("#bs-prot");
    var siteStatus = settingsEl && settingsEl.querySelector("#bs-site-status");
    var siteCert = settingsEl && settingsEl.querySelector("#bs-site-cert");
    var siteHost = settingsEl && settingsEl.querySelector("#bs-site-host");
    var siteCookies = settingsEl && settingsEl.querySelector("#bs-site-cookies");
    var siteDetail = settingsEl && settingsEl.querySelector("#bs-site-detail");
    if (profile) {
      profile.textContent = "Profile: %LOCALAPPDATA%\\UEFN-Ducky\\webview2_browser";
    }
    var a = api();
    if (!a) {
      if (eng) eng.textContent = "WebView2 (Chromium)";
      if (chrome) chrome.textContent = "Update the app for live version info";
      if (iso) iso.textContent = "Separate profile (not system Chrome)";
      return;
    }
    var fillRuntime = function (res) {
      if (!res) return;
      if (eng) eng.textContent = res.engine || "WebView2 (Chromium)";
      if (chrome) {
        var ver = res.browser_version || "";
        var major = res.chrome_major ? "Chromium " + res.chrome_major : "";
        chrome.textContent = ver
          ? major + (major ? " · " : "") + ver
          : "Unavailable (open a browser tab once)";
      }
      if (iso) iso.textContent = res.isolation || "Separate UserDataFolder";
      if (profile && res.user_data_dir) profile.textContent = "Profile: " + res.user_data_dir;
      if (ua && res.user_agent) ua.textContent = "UA: " + res.user_agent;
      if (prot && Array.isArray(res.protections)) {
        prot.innerHTML = "";
        res.protections.forEach(function (line) {
          var li = document.createElement("li");
          li.textContent = line;
          prot.appendChild(li);
        });
      }
    };
    if (typeof a.browser_site_security === "function") {
      Promise.resolve(a.browser_site_security(""))
        .then(function (res) {
          if (res && res.runtime) fillRuntime(res.runtime);
          else if (typeof a.browser_runtime_info === "function") {
            return Promise.resolve(a.browser_runtime_info()).then(fillRuntime);
          }
          var site = (res && res.site) || {};
          if (siteStatus) siteStatus.textContent = site.headline || "No active tab";
          if (siteCert) siteCert.textContent = site.certificate || "—";
          if (siteHost) siteHost.textContent = site.host || site.url || "—";
          if (siteCookies) {
            siteCookies.textContent =
              typeof site.cookie_count === "number"
                ? site.cookie_count + " cookie" + (site.cookie_count === 1 ? "" : "s")
                : "—";
          }
          if (siteDetail) siteDetail.textContent = site.detail || "";
          if (prot && Array.isArray(res.protections) && !prot.children.length) {
            res.protections.forEach(function (line) {
              var li = document.createElement("li");
              li.textContent = line;
              prot.appendChild(li);
            });
          }
        })
        .catch(function () {
          if (siteStatus) siteStatus.textContent = "Open a Browser tab to inspect the site";
          if (typeof a.browser_runtime_info === "function") {
            Promise.resolve(a.browser_runtime_info()).then(fillRuntime).catch(function () {});
          }
        });
      return;
    }
    if (typeof a.browser_runtime_info === "function") {
      Promise.resolve(a.browser_runtime_info())
        .then(fillRuntime)
        .catch(function () {
          if (chrome) chrome.textContent = "Could not read engine version";
        });
    }
  }

  function closeSettings() {
    if (searchChoice) {
      try {
        searchChoice.unmount();
      } catch (_) {}
      searchChoice = null;
    }
    if (settingsEl && settingsEl.parentNode) settingsEl.parentNode.removeChild(settingsEl);
    settingsEl = null;
    document.querySelectorAll(".browser-settings-overlay").forEach(function (el) {
      try {
        el.remove();
      } catch (_) {}
    });
    // Only lift cover — never scrub/hide_all (that blacked out every browser tab).
    setBrowserCover(false);
  }

  /** Never leave a full-screen overlay up — that bricks the whole app chrome. */
  function forceCloseSettings() {
    try {
      closeSettings();
    } catch (_) {
      settingsEl = null;
      searchChoice = null;
      setBrowserCover(false);
    }
  }

  /** Same DOM/CSS as core ChoiceDropdown when host mount API is unavailable. */
  function buildFallbackChoice(value, onChange) {
    var wrap = document.createElement("div");
    wrap.className = "choice-dropdown choice-dropdown--compact browser-settings-search-choice";
    var open = false;
    var menu = null;
    var trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "choice-dropdown-trigger";
    trigger.setAttribute("aria-haspopup", "listbox");
    trigger.setAttribute("aria-label", "Search engine");
    function labelFor(v) {
      for (var i = 0; i < SEARCH_OPTIONS.length; i++) {
        if (SEARCH_OPTIONS[i].value === v) return SEARCH_OPTIONS[i].label;
      }
      return v;
    }
    function paintTrigger() {
      trigger.innerHTML =
        '<span class="choice-dropdown-trigger-copy"><span class="choice-dropdown-trigger-label"></span></span>' +
        '<span class="choice-dropdown-chevron' +
        (open ? " is-open" : "") +
        '" aria-hidden="true"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 9l6 6 6-6"/></svg></span>';
      trigger.querySelector(".choice-dropdown-trigger-label").textContent = labelFor(value);
      trigger.classList.toggle("is-open", open);
      trigger.setAttribute("aria-expanded", open ? "true" : "false");
    }
    function closeMenu() {
      open = false;
      if (menu && menu.parentNode) menu.parentNode.removeChild(menu);
      menu = null;
      paintTrigger();
      document.removeEventListener("mousedown", onOutside, true);
    }
    function onOutside(e) {
      if (wrap.contains(e.target) || (menu && menu.contains(e.target))) return;
      closeMenu();
    }
    function openMenu() {
      closeMenu();
      open = true;
      paintTrigger();
      var rect = trigger.getBoundingClientRect();
      menu = document.createElement("div");
      menu.className = "choice-dropdown-menu";
      menu.setAttribute("role", "radiogroup");
      menu.style.cssText =
        "position:fixed;z-index:100060;left:" +
        rect.left +
        "px;top:" +
        (rect.bottom + 6) +
        "px;min-width:" +
        Math.max(200, rect.width) +
        "px;background:var(--dropdown-bg, #1a1a1e);border:1px solid var(--border);border-radius:var(--radius-sm);box-shadow:0 8px 24px var(--overlay, rgba(0,0,0,.4));";
      SEARCH_OPTIONS.forEach(function (opt) {
        var selected = opt.value === value;
        var row = document.createElement("label");
        row.className = "choice-dropdown-option" + (selected ? " is-selected" : "");
        row.innerHTML =
          '<input type="radio" name="bs-search-fb" value="' +
          opt.value +
          '"' +
          (selected ? " checked" : "") +
          " />" +
          '<span class="choice-dropdown-radio" aria-hidden="true"></span>' +
          '<span class="choice-dropdown-option-copy"><span class="choice-dropdown-option-label"></span></span>';
        row.querySelector(".choice-dropdown-option-label").textContent = opt.label;
        row.addEventListener("click", function (e) {
          e.preventDefault();
          value = opt.value;
          onChange(value);
          closeMenu();
          paintTrigger();
        });
        menu.appendChild(row);
      });
      document.body.appendChild(menu);
      document.addEventListener("mousedown", onOutside, true);
    }
    trigger.addEventListener("click", function () {
      if (open) closeMenu();
      else openMenu();
    });
    paintTrigger();
    wrap.appendChild(trigger);
    return wrap;
  }

  function ensureSettingsCss() {
    if (document.getElementById("browser-plugin-boot-css")) return;
    var style = document.createElement("style");
    style.id = "browser-plugin-boot-css";
    style.textContent =
      ".browser-header-badge{pointer-events:none;}" +
      ".browser-settings-overlay{position:fixed;inset:0;z-index:200000;background:rgba(0,0,0,.62);" +
      "display:flex;align-items:center;justify-content:center;padding:24px;}" +
      ".browser-settings-modal{width:min(520px,100%);max-height:min(80vh,720px);display:flex;flex-direction:column;" +
      "background:var(--dropdown-bg, #1a1a1e);border:1px solid var(--border, rgba(255,255,255,.1));" +
      "border-radius:10px;box-shadow:0 16px 48px rgba(0,0,0,.45);overflow:hidden;color:var(--text-primary,#ddd);}" +
      ".browser-settings-head{display:flex;align-items:center;justify-content:space-between;padding:12px 14px;" +
      "border-bottom:1px solid var(--border-subtle, rgba(255,255,255,.08));}" +
      ".browser-settings-head h2{margin:0;font-size:14px;font-weight:600;}" +
      ".browser-settings-close{font-size:18px;line-height:1;}" +
      ".browser-settings-body{flex:1;overflow:auto;padding:12px 14px;}" +
      ".browser-settings-section{margin-bottom:18px;}" +
      ".browser-settings-section h3{margin:0 0 8px;font-size:12px;text-transform:uppercase;" +
      "letter-spacing:.04em;color:var(--text-muted,#999);}" +
      ".browser-settings-field{display:flex;flex-direction:column;gap:4px;margin-bottom:8px;font-size:12px;}" +
      ".browser-settings-field>span{color:var(--text-muted,#999);}" +
      ".browser-settings-field input{height:30px;padding:0 10px;border-radius:6px;" +
      "border:1px solid var(--border, rgba(255,255,255,.12));background:rgba(255,255,255,.04);color:inherit;font:inherit;}" +
      ".browser-settings-choice,.browser-settings-search-choice{width:100%;max-width:none;}" +
      ".browser-settings-search-choice .choice-dropdown{width:100%;max-width:none;}" +
      ".browser-settings-hint{margin:0 0 8px;font-size:12px;color:var(--text-muted,#999);line-height:1.4;}" +
      ".browser-settings-check{display:flex;align-items:center;gap:8px;font-size:12px;margin:0 0 8px;cursor:pointer;}" +
      ".browser-settings-check input{margin:0;}" +
      ".browser-settings-mono{margin:0;font-size:11px;font-family:var(--font-mono,ui-monospace,monospace);" +
      "word-break:break-all;color:var(--text-muted,#999);}" +
      ".browser-settings-secure{display:flex;flex-direction:column;gap:6px;margin-bottom:10px;" +
      "padding:10px;border:1px solid var(--border-subtle, rgba(255,255,255,.08));border-radius:8px;" +
      "background:rgba(109,206,160,.06);}" +
      ".browser-settings-kv{display:flex;justify-content:space-between;gap:12px;font-size:12px;}" +
      ".browser-settings-kv span{color:var(--text-muted,#999);flex-shrink:0;}" +
      ".browser-settings-kv strong{font-weight:600;text-align:right;}" +
      ".browser-settings-prot{margin:8px 0 0;padding-left:18px;font-size:11px;color:var(--text-muted,#999);line-height:1.45;}" +
      ".browser-settings-prot li{margin-bottom:4px;}" +
      ".browser-settings-history{max-height:180px;overflow:auto;border:1px solid var(--border-subtle, rgba(255,255,255,.08));" +
      "border-radius:6px;margin-bottom:8px;}" +
      ".browser-settings-hist-row{display:flex;flex-direction:column;align-items:flex-start;gap:2px;width:100%;" +
      "padding:8px 10px;border:none;border-bottom:1px solid var(--border-subtle, rgba(255,255,255,.06));" +
      "background:transparent;color:inherit;font:inherit;text-align:left;cursor:pointer;}" +
      ".browser-settings-hist-row:hover{background:var(--tab-hover, rgba(255,255,255,.06));}" +
      ".browser-settings-hist-title{font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:100%;}" +
      ".browser-settings-hist-url{font-size:10px;color:var(--text-muted,#999);overflow:hidden;text-overflow:ellipsis;" +
      "white-space:nowrap;max-width:100%;}" +
      ".browser-settings-actions{display:flex;flex-wrap:wrap;gap:8px;}" +
      ".browser-settings-btn{padding:6px 10px;border-radius:6px;border:1px solid var(--border, rgba(255,255,255,.12));" +
      "background:rgba(255,255,255,.04);color:inherit;font-size:12px;cursor:pointer;}" +
      ".browser-settings-btn:hover{background:var(--tab-hover, rgba(255,255,255,.08));}" +
      ".browser-settings-btn.primary{background:var(--accent, #f5c451);color:#111;border-color:transparent;font-weight:600;}" +
      ".browser-settings-btn.danger{border-color:rgba(255,100,100,.35);color:#ffb4b4;}" +
      ".browser-settings-status{min-height:16px;margin:8px 0 0;font-size:11px;color:var(--text-muted,#999);}" +
      ".browser-settings-foot{padding:10px 14px;border-top:1px solid var(--border-subtle, rgba(255,255,255,.08));" +
      "display:flex;justify-content:flex-end;}" +
      ".browser-win-menu{position:fixed;z-index:200000;width:290px;max-height:min(70vh,520px);overflow:auto;padding:4px;" +
      "background:var(--dropdown-bg, #1a1a1e);border:1px solid var(--border, rgba(255,255,255,.1));border-radius:8px;" +
      "box-shadow:0 12px 32px rgba(0,0,0,.45);color:var(--text-primary,#ddd);}" +
      ".browser-win-menu hr{border:none;border-top:1px solid var(--border-subtle, rgba(255,255,255,.08));margin:4px 2px;}" +
      ".browser-win-row{display:flex;align-items:center;gap:8px;width:100%;padding:6px 8px;border:none;border-radius:5px;" +
      "background:transparent;color:inherit;font:inherit;font-size:12px;text-align:left;cursor:pointer;}" +
      ".browser-win-row:hover{background:var(--tab-hover, rgba(255,255,255,.07));}" +
      ".browser-win-label{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}" +
      ".browser-win-head{font-weight:600;}" +
      ".browser-win-head::before{content:'';width:7px;height:7px;border-radius:50%;flex-shrink:0;" +
      "background:var(--text-muted,#777);}" +
      ".browser-win-head.is-open::before{background:var(--green, #6dcea0);}" +
      ".browser-win-page{padding-left:23px;color:var(--text-muted,#aaa);}" +
      ".browser-win-page.is-active{color:var(--text-primary,#ddd);}" +
      ".browser-win-count{font-size:10px;font-weight:400;color:var(--text-muted,#888);}" +
      ".browser-win-forget{padding:0 4px;border-radius:4px;color:var(--text-muted,#888);font-size:14px;line-height:1;}" +
      ".browser-win-forget:hover{background:rgba(255,255,255,.1);color:var(--text-primary,#ddd);}" +
      ".browser-win-new{color:var(--accent, #f5c451);}" +
      ".browser-win-note{margin:0;padding:6px 8px;font-size:11px;color:#ffb4b4;}";
    document.head.appendChild(style);
  }

  function onOpenSettingsEvent() {
    openSettings();
  }

  /** The plugin's settings changed (Settings, or another account's came in): open pages follow. */
  function onPrefsChanged(e) {
    if (e.detail && e.detail.pluginId === PLUGIN_ID) tell({ type: "prefs" });
  }

  /** What the Browser's pages say and ask. */
  function onPanelMessage(e) {
    var d = e.data;
    if (!d || d.channel !== CHANNEL) return;
    if (!pages().some(function (f) { return f.contentWindow === e.source; })) return;
    var tab = typeof d.tab === "string" && d.tab.indexOf(TAB_PREFIX) === 0 ? d.tab : "";
    function reply(msg) {
      e.source.postMessage(Object.assign({ channel: CHANNEL, id: d.id }, msg), "*");
    }
    function failed(err) {
      reply({ ok: false, error: err.message });
    }
    if (d.type === "load") {
      var off = cacheCall("plugin_cache_get", "shield");
      off.catch(function () {});
      readWindows().then(function () { return off; }).then(function (doc) {
        // Empty, as for most people: once more, now that the windows could surely be read.
        return doc.v ? doc : cacheCall("plugin_cache_get", "shield");
      }).then(function (shield) {
        var win = Object.assign({}, windows, unsaved)[tab] || null;
        if (win && wanted[tab]) win = Object.assign({}, win, { active: wanted[tab] });
        delete wanted[tab];
        // Its pages load again as they were: no new visits.
        (win ? win.tabs : []).forEach(function (t) { seen[tab + "::" + t.id] = { url: t.url, at: 0 }; });
        reply({ ok: true, window: win, shield: shield.off || [] });
      }).catch(failed);
    } else if (d.type === "history") {
      readHistory().then(function (rows) { reply({ ok: true, rows: rows }); }).catch(failed);
    } else if (d.type === "shield" && typeof d.site === "string" && d.site) {
      changeDoc("shield", function (doc) {
        var off = (doc.off || []).filter(function (site) { return site !== d.site; });
        return { off: d.off ? off.concat(d.site) : off };
      }).then(function (doc) {
        tell({ type: "shield", off: doc.off });
        reply({ ok: true, off: doc.off });
      }).catch(failed);
    } else if (d.type === "window-state" && tab) {
      noteWindow(tab, d.value && Array.isArray(d.value.tabs) ? d.value : null);
    } else if (d.type === "close-editor-tab") {
      // An older page doesn't name its tab: the first Browser tab.
      var btn = document.querySelector(
        (tab ? '[data-tab-id="' + cssEscape(tab) + '"]' : '[data-tab-id^="' + TAB_PREFIX + '"]') + " .editor-tab-close-btn");
      if (btn) btn.click();
    }
  }

  function attach() {
    document.addEventListener("click", onTriggerClick, true);
    document.addEventListener("keydown", onKey, true);
    window.addEventListener("ducky:browser-settings", onOpenSettingsEvent);
    window.addEventListener("uefn-plugin-prefs", onPrefsChanged);
    window.addEventListener("message", onPanelMessage);
    wrapPanelPush();
    // Pages that loaded before this script: what they asked and said until now reached nobody.
    tell({ type: "hello" });
  }

  function cleanup() {
    gone = true;
    closeMenu();
    closeSettings(); // also unmounts ChoiceDropdown + lifts UI cover
    document.removeEventListener("click", onTriggerClick, true);
    document.removeEventListener("keydown", onKey, true);
    window.removeEventListener("ducky:browser-settings", onOpenSettingsEvent);
    window.removeEventListener("uefn-plugin-prefs", onPrefsChanged);
    window.removeEventListener("message", onPanelMessage);
    var css = document.getElementById("browser-plugin-boot-css");
    if (css) css.remove();
  }

  window.__duckyPluginBootCleanups = window.__duckyPluginBootCleanups || {};
  window.__duckyPluginBootCleanups[PLUGIN_ID] = cleanup;
  attach();
})();
