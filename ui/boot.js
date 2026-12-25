/**
 * Browser plugin shell.boot — the header button drops down the Browser windows. Each window is a
 * Browser editor tab (`plugin:browser:browser`, `…~<id>`) with its page tabs inside (ui/index.html
 * tab strip). This script keeps what is saved: each window's pages, so a closed window or a restart
 * brings them back. A private window (`…~private<letters>`) keeps nothing. It runs in Ducky's main
 * window and in every window of its own that shows the Browser.
 */
(function () {
  "use strict";

  var shared = (window.__duckyBrowserPlugin = window.__duckyBrowserPlugin || {});

  var PLUGIN_ID = "browser";
  var PANEL_ID = "browser";
  var TAB_PREFIX = "plugin:browser:browser";
  var PRIVATE_TAB = /^plugin:browser:browser~private[a-z0-9]{0,5}$/;
  var PROFILE_TAB = /^plugin:browser:browser~u([a-z0-9]{6})[a-z0-9]{5}$/;
  var HISTORY_MAX = 200;
  /** Closed windows kept in the list; the oldest beyond this are forgotten. */
  var CLOSED_MAX = 20;
  /** Messages between this script and the Browser's pages. */
  var CHANNEL = "browser-plugin-boot";
  var PAGE_PATH = /^\/plugin-ui\/(~[0-9a-f]{32}\/)?browser\/ui\/index\.html$/;

  /** This is a window of its own, not Ducky's main one: no globe here. */
  var inFocus = /[?&]focus=/.test(window.location.search);
  /** The same script in Ducky's other windows. */
  var others = window.BroadcastChannel ? new BroadcastChannel("browser-plugin-windows") : null;

  function isPrivateWindow(tab) {
    return PRIVATE_TAB.test(tab);
  }

  /** The added profile (before 1.0.58) a window belonged to: its six letters, or "". */
  function profileOf(tab) {
    var m = PROFILE_TAB.exec(tab);
    return m ? m[1] : "";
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
    // One was added on the store's page, or went: a list of them on screen is read again.
    if (ev.type === "browser_extensions") tell({ type: "extensions" });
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
  //   profiles {v, added: [{id, name}], moved}: the added profiles of before 1.0.58, as long as
  //     their logins are on this PC; `moved` once their windows and history-<id> are taken over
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

  /** The windows with `now`'s changes in, and the oldest closed ones beyond CLOSED_MAX gone. Only
   *  Ducky's main window knows which are closed; those of an old profile wait to be looked at. */
  function withChanges(old, now) {
    var all = Object.assign({}, old, now);
    var open = openTabIds();
    var closed = Object.keys(all).filter(function (tab) {
      if (!all[tab]) delete all[tab];
      return !inFocus && all[tab] && !all[tab].kept && open.indexOf(tab) < 0;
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

  /** A Browser page told what it has open now (null: its last page was closed). A private
   *  window leaves nothing behind. */
  function noteWindow(tab, value) {
    if (isPrivateWindow(tab) || profileOf(tab)) return;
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
  var began = {};     // pane id -> true once it was seen loading in this window
  var cleared = 0;    // goes up when the history is cleared: a save that fails after it stays gone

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
    var mine = era;
    var was = cleared;
    visits = [];
    if (!now.length) return Promise.resolve();
    return changeDoc("history", function (doc) {
      return { rows: withVisits(doc.rows, now) };
    }).catch(function (err) {
      if (mine !== era || was !== cleared) return;
      visits = now.concat(visits).slice(-HISTORY_MAX);
      throw err;
    });
  }, function () {});

  /** One visit per page: when it finished loading at a new address (a page load sends six
   *  events). Its title may come after that; one that keeps changing it is not followed. The app
   *  tells only the window a page is in: that one writes it down, and the others hear of it, for the
   *  page may move there. One that came into a window of its own with its tab is no new visit. */
  function noteVisit(ev) {
    if (ev.private) return;
    if (ev.loading) began[ev.pane_id] = true;
    if (ev.loading || !/^https?:\/\//i.test(ev.url || "") || ev.url.length > 4000) return;
    var tab = String(ev.pane_id).split("::")[0];
    if (isPrivateWindow(tab) || profileOf(tab)) return;
    if (/^https?:\/\/(127\.0\.0\.1|localhost|\[::1\])(:|\/|$)/i.test(ev.url) || ev.url.indexOf("/plugin-ui/") >= 0) return;
    var was = seen[ev.pane_id] || {};
    var late = was.url === ev.url;
    var title = String(ev.title || "").slice(0, 200);
    if (late && (was.title === title || Date.now() - was.at > 10000)) return;
    var came = inFocus && !began[ev.pane_id];
    var now = {};
    now[ev.pane_id] = seen[ev.pane_id] = { url: ev.url, title: title, at: came ? 0 : late ? was.at : Date.now() };
    if (came) return;
    post({ seen: now });
    visits.push({ url: ev.url, title: title, at: Date.now(), late: late });
    saveHistorySoon(2000);
  }

  function readHistory() {
    return readDoc("history").then(function (doc) { return withVisits(doc.rows, visits); });
  }

  function dropVisits() {
    visits = [];
    cleared += 1;
  }

  function clearHistory() {
    dropVisits();
    post({ cleared: true });
    return changeDoc("history", function () { return { rows: [] }; });
  }

  /* ── What this app can do ─────────────────────────────────────────────── */

  var features = [];   // "extensions", "store_page"…; an app without them doesn't say any
  var asking = null;

  /** Ask the app once per start what it can do. One that doesn't answer can do nothing new. */
  function askFeatures() {
    if (asking) return asking;
    if (!window.pywebview || !window.pywebview.api) return Promise.reject(new Error("Ducky is still starting"));
    asking = Promise.race([
      Promise.resolve().then(function () { return window.pywebview.api.browser_runtime_info(); }),
      new Promise(function (yes) { setTimeout(yes, 10000); }),
    ]).then(function (res) {
      features = res && Array.isArray(res.features) ? res.features : [];
    }, function () {});
    return asking;
  }

  /** The app keeps the logins of an old profile apart and can delete them. */
  function hasProfiles() {
    return features.indexOf("profiles") >= 0;
  }

  /* ── The profiles of before 1.0.58 ────────────────────────────────────── */

  // There is one set of logins now. What was in an added profile stays: its windows and its
  // history come to the others, its logins wait on this PC until the person deletes them.

  var tabOf = new WeakMap();  // a Browser page's window -> its editor tab, as the page said
  var moving = null;

  /** Once: the saved windows of added profiles become closed windows like the others, under new
   *  ids, and their history joins the one there is. A step that failed (the data is still locked)
   *  is done by the next call. Each part may run twice without harm, and only one Ducky window at
   *  a time does it. */
  function moveProfiles() {
    if (moving) return moving;
    var mine = era;
    // Without locks each document still waits its turn; a turn inside a turn would wait for ever.
    moving = (navigator.locks ? inTurn : function (_, job) { return job(); })("old-profiles", function () {
      return readDoc("profiles").then(function (doc) {
        if (doc.moved) return;
        var added = (doc.added || []).map(function (p) { return p.id; });
        return readWindows().then(function () {
          same(mine);
          Object.keys(windows).forEach(function (tab) {
            if (profileOf(tab) && added.indexOf(profileOf(tab)) < 0) added.push(profileOf(tab));
          });
          if (!added.length) return; // most people never had one
          return changeDoc("windows", function (now) { return { windows: withoutOwners(now.windows || {}) }; })
            .then(keepWindows).then(function () {
              return added.reduce(function (before, id) {
                return before.then(function () { return moveHistory(id, mine); });
              }, Promise.resolve());
            }).then(function () {
              same(mine);
              return changeDoc("profiles", function (now) { return Object.assign({}, now, { moved: true }); });
            });
        });
      });
    });
    moving.catch(function () { if (mine === era) moving = null; });
    return moving;
  }

  function same(mine) {
    if (mine !== era) throw new Error("the account changed");
  }

  /** The windows, those of an added profile under a new id. */
  function withoutOwners(all) {
    var out = {};
    Object.keys(all).forEach(function (tab) {
      if (profileOf(tab)) out[TAB_PREFIX + "~" + randomLetters(6)] = Object.assign({}, all[tab], { kept: true });
      else out[tab] = all[tab];
    });
    return out;
  }

  function moveHistory(id, mine) {
    var key = "history-" + id;
    return readDoc(key).then(function (old) {
      same(mine);
      if (!old.rows || !old.rows.length) return;
      return changeDoc("history", function (doc) {
        var have = doc.rows || [];
        var more = old.rows.filter(function (r) { return !have.some(function (h) { return h.url === r.url; }); });
        var rows = have.concat(more).sort(function (a, b) { return (b.at || 0) - (a.at || 0); });
        return { rows: rows.slice(0, HISTORY_MAX) };
      }).then(function () {
        same(mine);
        return changeDoc(key, function () { return { rows: [] }; });
      });
    });
  }

  /** The old profiles whose logins are still on this PC: [{id, name}]. An app that can't delete
   *  them has none to show. */
  function oldProfiles() {
    return askFeatures().then(function () {
      if (!hasProfiles()) return [];
      return readDoc("profiles").then(function (doc) {
        return (doc.added || []).map(function (p) { return { id: p.id, name: p.name }; });
      });
    });
  }

  /** The app asks the person, then drops the logins; only then the name goes here too. */
  function removeProfile(id) {
    var mine = era;
    return moveProfiles().then(oldProfiles).then(function (list) {
      if (!list.some(function (p) { return p.id === id; })) throw new Error("These logins were deleted already.");
      return window.pywebview.api.browser_pane_logins("profile_remove", JSON.stringify({ profile: id }));
    }).then(function (res) {
      if (!res || res.ok !== true) throw new Error((res && res.error) || "Ducky didn't answer");
      if (mine !== era) throw new Error("the account changed");
      return changeDoc("profiles", function (doc) {
        return Object.assign({}, doc, { added: (doc.added || []).filter(function (p) { return p.id !== id; }) });
      });
    });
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
    unsaved = {};
    windows = {};
    visits = [];
    moving = null;
    tell({ type: "account", keep: was === "" });
  }

  /* ── Windows: the header button's list ─────────────────────────────────── */

  var menuEl = null;
  var menuNote = "";
  /** How long the list takes to go back into the globe: Ducky's own `.menu-pop.is-closing`. */
  var CLOSING_MS = 150;

  var elsewhere = []; // tabs that sit in a window of their own, as the app last said

  /** Never rejects and never takes long: an app that doesn't know has none. */
  function askElsewhere() {
    return Promise.race([
      Promise.resolve().then(function () { return window.pywebview.api.list_focus_tab_ids(); }),
      new Promise(function (yes) { setTimeout(yes, 1000); }),
    ]).then(function (ids) {
      if (Array.isArray(ids)) elsewhere = ids.filter(function (id) { return String(id).indexOf(TAB_PREFIX) === 0; });
    }, function () {});
  }

  function isElsewhere(tab) {
    return elsewhere.indexOf(tab) >= 0 && listTabIds().indexOf(tab) < 0;
  }

  /** The Browser's tabs that are open anywhere, as far as this window knows. */
  function openTabIds() {
    return listTabIds().concat(elsewhere.filter(isElsewhere));
  }

  /** Bring the window of its own that has this tab to the front. */
  function raise(tab) {
    Promise.resolve().then(function () { return window.pywebview.api.raise_focus_window(tab); }).catch(function () {});
  }

  /** Every window: the open ones and the saved ones, newest first. A private window is only
   *  ever an open one. */
  function browserWindows() {
    var all = Object.assign({}, windows, unsaved);
    var open = openTabIds();
    var out = [];
    Object.keys(all).forEach(function (tab) {
      var v = all[tab];
      if (tab.indexOf(TAB_PREFIX) !== 0 || isPrivateWindow(tab) || !v || !Array.isArray(v.tabs) || !v.tabs.length) return;
      if (profileOf(tab)) return; // about to come back as a window like the others (moveProfiles)
      out.push({ tab: tab, tabs: v.tabs, active: v.active, at: +v.at || 0, open: open.indexOf(tab) >= 0, kept: v.kept });
    });
    open.forEach(function (tab) {
      if (profileOf(tab) || out.some(function (w) { return w.tab === tab; })) return;
      out.push({ tab: tab, tabs: [], at: Date.now(), open: true, private: isPrivateWindow(tab) });
    });
    out.sort(function (a, b) { return (b.open - a.open) || (b.at - a.at); });
    var closed = out.filter(function (w) { return !w.open && !w.kept; });
    return out.filter(function (w) { return closed.indexOf(w) < CLOSED_MAX; });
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
    if (isElsewhere(tab)) {
      raise(tab);
      if (sub) post({ show: tab, sub: sub });
      return;
    }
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
    openWindow(TAB_PREFIX + "~" + randomLetters(6));
  }

  /** Press the close button of an editor tab. */
  function closeEditorTab(tab) {
    var btn = document.querySelector('[data-tab-id="' + cssEscape(tab) + '"] .editor-tab-close-btn');
    if (btn) btn.click();
  }

  function randomLetters(n) {
    var abc = "abcdefghijklmnopqrstuvwxyz0123456789";
    var out = "";
    for (var i = 0; i < n; i++) out += abc[Math.floor(Math.random() * abc.length)];
    return out;
  }

  /** A window beside the others with nothing kept: the app keeps its logins apart and drops them
   *  when it closes, and this script saves neither its pages nor its history. */
  function newPrivateWindow() {
    closeMenu();
    var tab = TAB_PREFIX + "~private" + randomLetters(5);
    openWindow(tab);
    return tab;
  }

  var hasPrivate = false;

  /** Learn whether the app has private windows. They came with `browser_pane_logins`: an app that
   *  refuses it would keep such a window's logins with all the others, so it isn't offered there.
   *  Nobody waits long for an app that is busy with the logins. A late answer still reaches the
   *  pages. */
  function askPrivate() {
    if (hasPrivate) return Promise.resolve();
    var late = false;
    return Promise.race([
      Promise.resolve().then(function () {
        return window.pywebview.api.browser_pane_logins("state");
      }).then(function (st) {
        hasPrivate = !!st;
        if (late && hasPrivate) tellAbilities();
      }, function () {}),
      new Promise(function (go) { setTimeout(function () { late = true; go(); }, 3000); }),
    ]);
  }

  /** What the Browser's pages may offer: what the app says it can do, and "private" windows. */
  function abilities() {
    var mine = features.filter(function (f) { return f !== "profiles"; });
    return hasPrivate ? mine.concat("private") : mine;
  }

  /** Every page hears what the app can do. */
  function tellAbilities() {
    pages().forEach(function (f) {
      if (!tabOf.has(f.contentWindow)) return; // still starting: its `load` asks for them
      f.contentWindow.postMessage({ channel: CHANNEL, type: "profiles", features: abilities() }, "*");
    });
  }

  /** Open `url` in a new page tab of the first open window, never of a private one. */
  function openAddress(url) {
    var tab = listTabIds().filter(function (id) { return !isPrivateWindow(id); })[0];
    if (tab && typeof window.__uefnPanelPush === "function") {
      window.__uefnPanelPush({ type: "browser_pane_new_window", pane_id: tab, url: url });
    }
  }

  var ICONS = {
    window: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/>',
    private: '<path d="M3 11h18M6 11l2-6h8l2 6"/><circle cx="7.5" cy="16" r="3"/><circle cx="16.5" cy="16" r="3"/><path d="M10.5 16h3"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
  };

  function icon(name) {
    var el = document.createElement("span");
    el.className = "browser-win-icon";
    el.setAttribute("aria-hidden", "true");
    el.innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"' +
      ' stroke-linecap="round" stroke-linejoin="round">' + ICONS[name] + "</svg>";
    return el;
  }

  /** A page's icon: the first letter of its site. */
  function letter(url) {
    var el = document.createElement("span");
    el.className = "browser-win-icon browser-win-letter";
    el.setAttribute("aria-hidden", "true");
    el.textContent = (Array.from(hostOf(url))[0] || "•").toUpperCase();
    return el;
  }

  function menuRow(cls, mark, text, onPick) {
    var row = document.createElement("button");
    row.type = "button";
    row.className = "browser-win-row " + cls;
    row.setAttribute("role", "menuitem");
    var label = document.createElement("span");
    label.className = "browser-win-label";
    label.textContent = text;
    row.title = text;
    row.append(mark, label);
    row.addEventListener("click", function (e) {
      e.stopPropagation();
      onPick();
    });
    return row;
  }

  /** "3 tabs, in its own window" */
  function whereWords(w) {
    var where = !w.open ? "closed" : isElsewhere(w.tab) ? "in its own window" : "open";
    return (w.tabs.length > 1 ? w.tabs.length + " tabs, " : "") + where;
  }

  /** `again`: the list is built anew where it stands, without growing out of the globe once more. */
  function openMenuAt(btn, again) {
    dropMenu();
    ensureCss();
    warm();
    var wins = browserWindows();
    // menu-pop: the app cuts it out of the native pages under it.
    menuEl = document.createElement("div");
    menuEl.className = "menu-pop browser-win-menu no-drag";
    menuEl.setAttribute("role", "menu");
    menuEl.setAttribute("aria-label", "Browser windows");
    menuEl.addEventListener("keydown", onMenuKey);
    if (again) menuEl.style.animation = "none";
    if (menuNote) {
      var note = document.createElement("p");
      note.className = "browser-win-note";
      note.textContent = menuNote;
      menuEl.appendChild(note);
    }
    wins.forEach(function (w, i) {
      var active = w.tabs.filter(function (t) { return t.id === w.active; })[0] || w.tabs[0];
      var name = w.private ? "Private window" : w.tabs.length ? pageName(active) : "Browser";
      var cls = "browser-win-head" + (w.open ? " is-open" : "") + (w.private ? " is-private" : "");
      var head = menuRow(cls, icon(w.private ? "private" : "window"), name, function () {
        showWindow(w.tab, "");
      });
      head.setAttribute("data-win", w.tab);
      var count = document.createElement("span");
      count.className = "browser-win-count";
      count.textContent = whereWords(w);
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
          openMenuAt(btn, true);
        });
        head.appendChild(forget);
      }
      if (i) menuEl.appendChild(document.createElement("hr"));
      menuEl.appendChild(head);
      w.tabs.forEach(function (t) {
        var row = menuRow("browser-win-page" + (t.id === w.active ? " is-active" : ""), letter(t.url), pageName(t), function () {
          showWindow(w.tab, t.id);
        });
        row.setAttribute("data-page", t.id);
        menuEl.appendChild(row);
      });
    });
    if (wins.length) menuEl.appendChild(document.createElement("hr"));
    menuEl.appendChild(menuRow("browser-win-new", icon("plus"), "New window", newWindow));
    if (hasPrivate) menuEl.appendChild(menuRow("browser-win-private", icon("private"), "New private window", newPrivateWindow));
    var r = btn.getBoundingClientRect();
    var left = Math.round(Math.max(8, Math.min(r.left, window.innerWidth - 300)));
    menuEl.style.top = Math.round(r.bottom + 4) + "px";
    menuEl.style.left = left + "px";
    menuEl.style.transformOrigin = Math.round(r.left + r.width / 2 - left) + "px 0px";
    document.body.appendChild(menuEl);
    menuEl.querySelector(".browser-win-row").focus({ preventScroll: true });
    setTimeout(function () {
      if (menuEl) document.addEventListener("mousedown", onMenuOutside, true);
    }, 0);
  }

  function onMenuOutside(e) {
    if (menuEl && !menuEl.contains(e.target) && !isBrowserHeaderBtn(e.target)) closeMenu();
  }

  /** Enter and Space press a row by themselves. */
  function onMenuKey(e) {
    var rows = Array.prototype.slice.call(menuEl.querySelectorAll(".browser-win-row"));
    var i = rows.indexOf(document.activeElement);
    var to = {
      ArrowDown: (i + 1) % rows.length,
      ArrowUp: (i > 0 ? i : rows.length) - 1,
      Home: 0,
      End: rows.length - 1,
    }[e.key];
    if (to !== undefined) rows[to].focus();
    else if (e.key === "Tab") closeMenu();
    else return;
    e.preventDefault();
    e.stopPropagation();
  }

  /** The list goes back into the globe, then it is gone. */
  function closeMenu() {
    document.removeEventListener("mousedown", onMenuOutside, true);
    if (!menuEl) return;
    var el = menuEl;
    menuEl = null;
    if (el.contains(document.activeElement)) (findTrigger() || document.activeElement).focus({ preventScroll: true });
    el.style.animation = "";
    el.classList.add("is-closing");
    setTimeout(function () { el.remove(); }, CLOSING_MS);
  }

  /** Every list at once, also one still on its way out: there is never a second one. */
  function dropMenu() {
    document.removeEventListener("mousedown", onMenuOutside, true);
    menuEl = null;
    document.querySelectorAll(".browser-win-menu").forEach(function (el) { el.remove(); });
  }

  // The header button drops down the windows (straight to the Browser when there is none).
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
    var asked = Promise.all([askPrivate(), askElsewhere()]);
    // Read again (another Ducky window may have changed them), but the list never waits long.
    Promise.race([
      moveProfiles().catch(function () {}).then(readWindows).then(function () {
        return "";
      }, function (err) {
        return "Saved windows can't be read yet: " + err.message;
      }).then(function (note) {
        return asked.then(function () { return note; });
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
    if (e.key === "Escape" && menuEl) closeMenu();
  }

  /* ── A warm start ─────────────────────────────────────────────────────── */

  var warmedAt = -Infinity;
  var warmRefused = false;

  /** The pointer on the globe means a page may be wanted soon: the app starts the browser engine
   *  now, so it comes up at once. An older app doesn't know the word; it is never asked again. */
  function warm() {
    var a = api();
    if (warmRefused || !a || typeof a.browser_pane_command !== "function" || Date.now() - warmedAt < 60000) return;
    warmedAt = Date.now();
    Promise.resolve().then(function () {
      return a.browser_pane_command("", "warm");
    }).then(function (res) {
      if (res && res.ok === false) warmRefused = true;
    }, function () {});
  }

  function onPointerOver(e) {
    if (isBrowserHeaderBtn(e.target)) warm();
  }

  function ensureCss() {
    if (document.getElementById("browser-plugin-boot-css")) return;
    var style = document.createElement("style");
    style.id = "browser-plugin-boot-css";
    style.textContent =
      ".browser-win-menu{position:fixed;z-index:200000;width:290px;max-height:min(70vh,520px);overflow:auto;padding:4px;" +
      "background:var(--dropdown-bg);border:1px solid var(--border);border-radius:var(--radius);" +
      "box-shadow:var(--shadow-dropdown);color:var(--fg);}" +
      ".browser-win-menu hr{border:none;border-top:1px solid var(--border-subtle);margin:4px 2px;}" +
      ".browser-win-row{display:flex;align-items:center;gap:8px;width:100%;padding:6px 8px;border:none;border-radius:var(--radius-sm);" +
      "background:transparent;color:inherit;font:inherit;font-size:12px;text-align:left;cursor:pointer;outline:none;}" +
      ".browser-win-row:hover,.browser-win-row:focus{background:var(--tab-hover);}" +
      ".browser-win-row:focus-visible{box-shadow:inset 0 0 0 1px var(--border-focus);}" +
      ".browser-win-label{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}" +
      ".browser-win-icon{display:inline-flex;align-items:center;justify-content:center;flex:0 0 16px;width:16px;height:16px;" +
      "color:var(--fg-dim);}" +
      ".browser-win-letter{border-radius:var(--radius-sm);background:var(--bg-hover);font-size:10px;font-weight:600;line-height:16px;}" +
      ".browser-win-head{font-weight:600;}" +
      ".browser-win-head.is-open .browser-win-icon{color:var(--green);}" +
      ".browser-win-head.is-private .browser-win-icon{color:var(--purple);}" +
      ".browser-win-page{padding-left:24px;color:var(--muted);}" +
      ".browser-win-page.is-active{color:var(--fg);}" +
      ".browser-win-count{font-size:10px;font-weight:400;color:var(--muted);}" +
      ".browser-win-forget{padding:0 4px;border-radius:var(--radius-sm);color:var(--muted);font-size:14px;line-height:1;}" +
      ".browser-win-forget:hover{background:var(--bg-hover);color:var(--fg);}" +
      ".browser-win-note{margin:0;padding:6px 8px;font-size:11px;color:var(--fg-dim);}";
    document.head.appendChild(style);
  }

  /* ── Settings: a page of the Browser's own (ducky://settings) ──────────── */

  var loaded = new WeakSet();  // pages whose `load` was answered
  var sections = {};           // tab id -> the settings section to show once its page has loaded

  /** Bring a window that isn't private to the front and show the settings in it: the one that
   *  asks (`from`), else the newest open one, else the newest saved one, else a new one. */
  function openSettings(section, from) {
    section = typeof section === "string" ? section : "";
    function show(tab) {
      if (isElsewhere(tab)) {
        raise(tab);
        return post({ show: tab, section: section });
      }
      var page = pages().filter(function (f) { return tabOf.get(f.contentWindow) === tab; })[0];
      if (page && loaded.has(page.contentWindow)) tellSection(page.contentWindow, section);
      else sections[tab] = section;
      showWindow(tab, "");
    }
    function newest() {
      return browserWindows().filter(function (w) { return !w.private; })[0];
    }
    if (from && !isPrivateWindow(from) && listTabIds().indexOf(from) >= 0) return Promise.resolve(show(from));
    return askElsewhere().then(function () {
      var win = newest();
      if (win && win.open) return show(win.tab);
      return Promise.race([
        readWindows().catch(function () {}),
        new Promise(function (yes) { setTimeout(yes, 1000); }),
      ]).then(function () {
        var saved = newest();
        show(saved ? saved.tab : TAB_PREFIX);
      });
    });
  }

  function tellSection(page, section) {
    page.postMessage({ channel: CHANNEL, type: "open-settings", section: section }, "*");
  }

  function onSettingsEvent(e) {
    openSettings(e.detail && e.detail.section);
  }

  /** Settings no longer used: gone from the prefs once, so nothing reads them by mistake. An app
   *  without `browser_pane_logins` still keeps logins by them: there they stay until it is updated. */
  function dropOldSettings() {
    var host = window.__duckyPluginHost && window.__duckyPluginHost.forPlugin
      ? window.__duckyPluginHost.forPlugin(PLUGIN_ID) : null;
    var now = (host && host.prefs && host.prefs.get()) || {};
    var patch = {};
    ["keepLogins", "enableCdp"].forEach(function (id) {
      if (now[id] !== undefined && now[id] !== null) patch[id] = null;
    });
    if (!Object.keys(patch).length) return;
    Promise.resolve().then(function () {
      return window.pywebview.api.browser_pane_logins("state");
    }).then(function (known) {
      if (known) host.prefs.set(patch);
    }).catch(function () {});
  }

  /* ── What a Browser page may ask the app ──────────────────────────────── */

  var LOGIN_ACTIONS = [
    "state", "unlock", "setup", "lock", "fresh", "forget", "google", "accounts", "account_add", "account_remove",
    "extensions", "extension_add", "extension_set", "extension_remove", "extension_update",
  ];
  var APP_METHODS = [
    "browser_pane_logins", "browser_clear_browsing_data", "browser_runtime_info", "browser_site_security",
    "browser_sites_list", "browser_site_remove", "browser_pane_command",
  ];

  /** May the page in window `tab` ask for this? Of the pane commands only what it does with a
   *  download, and only on a page of its own window. */
  function mayAsk(tab, name, args) {
    if (APP_METHODS.indexOf(name) < 0) return false;
    if (name === "browser_pane_logins") return LOGIN_ACTIONS.indexOf(args[0]) >= 0;
    if (name === "browser_pane_command") return !!tab && String(args[0]).indexOf(tab + "::") === 0 && args[1] === "download";
    return true;
  }

  /** Call an app method for the page in window `tab`. Extensions and clearing always mean the
   *  person's one set of logins. No time limit: some of these wait for the person. */
  function askAppFor(tab, name, args) {
    args = Array.isArray(args) ? args.slice() : [];
    if (!mayAsk(tab, name, args)) return Promise.reject(new Error("The Browser's pages may not ask for that."));
    return askFeatures().then(function () {
      if (name === "browser_pane_logins" && args[0].indexOf("extension") === 0) {
        var given = args[1] ? JSON.parse(args[1]) : {};
        args = [args[0], JSON.stringify(Object.assign({}, given, { profile: "" }))];
      } else if (name === "browser_clear_browsing_data") {
        // Without a kind the app clears everything, and an older app takes the kind alone.
        if (typeof args[0] !== "string" || !args[0]) throw new Error("The page didn't say what to clear.");
        args = hasProfiles() ? [args[0], ""] : [args[0]];
      }
      var a = window.pywebview.api;
      if (typeof a[name] !== "function") throw new Error("This version of Ducky can't do that.");
      return a[name].apply(a, args);
    });
  }

  /** The plugin's settings changed (Settings, or another account's came in): open pages follow. */
  function onPrefsChanged(e) {
    if (e.detail && e.detail.pluginId === PLUGIN_ID) tell({ type: "prefs" });
  }

  /** The sites the blocker is off for. An empty answer while the data is still locked looks like
   *  "none": asked once more after the windows could surely be read. */
  function readShield(windowsRead) {
    return cacheCall("plugin_cache_get", "shield").then(function (doc) {
      return doc.v ? doc : windowsRead.then(function () { return cacheCall("plugin_cache_get", "shield"); });
    });
  }

  /** What the Browser's pages say and ask. */
  function onPanelMessage(e) {
    var d = e.data;
    if (!d || d.channel !== CHANNEL) return;
    if (!pages().some(function (f) { return f.contentWindow === e.source; })) return;
    var tab = typeof d.tab === "string" && d.tab.indexOf(TAB_PREFIX) === 0 ? d.tab : "";
    var source = e.source; // the event forgets it once that page is closed
    if (tab) tabOf.set(source, tab);
    function say(msg) {
      source.postMessage(Object.assign({ channel: CHANNEL }, msg), "*");
    }
    function reply(msg) {
      say(Object.assign({ id: d.id }, msg));
    }
    function failed(err) {
      reply({ ok: false, error: err.message });
    }
    if (d.type === "load") {
      say({ type: "here" });
      if (profileOf(tab)) {
        // A window of an old profile, open from before: its pages wait among the closed windows.
        moveProfiles().then(function () { closeEditorTab(tab); }).catch(failed);
        return;
      }
      var read = readWindows();
      // The tabs wait for nothing else: the rest follows in messages of its own.
      readShield(read).then(function (doc) { say({ type: "shield", off: doc.off || [], start: true }); }).catch(function () {});
      read.then(function () {
        var win = Object.assign({}, windows, unsaved)[tab] || null;
        if (win && wanted[tab]) win = Object.assign({}, win, { active: wanted[tab] });
        delete wanted[tab];
        // Its pages load again as they were: no new visits.
        var pagesOf = {};
        (win ? win.tabs : []).forEach(function (t) { pagesOf[tab + "::" + t.id] = { url: t.url, at: 0 }; });
        Object.assign(seen, pagesOf);
        if (inFocus) post({ seen: pagesOf });
        reply({ ok: true, window: win });
        loaded.add(source);
        if (tab in sections) tellSection(source, sections[tab]);
        delete sections[tab];
        moveProfiles().catch(function () {}); // tried again with the next page or the globe
      }).catch(failed);
      askFeatures().then(tellAbilities, function () {});
      askPrivate().then(tellAbilities);
    } else if (d.type === "history") {
      readHistory().then(function (rows) { reply({ ok: true, rows: rows }); }).catch(failed);
    } else if (d.type === "clear-history") {
      clearHistory().then(function () { reply({ ok: true }); }).catch(failed);
    } else if (d.type === "profile" && d.op === "old") {
      oldProfiles().then(function (list) { reply({ ok: true, profiles: list }); }).catch(failed);
    } else if (d.type === "profile" && d.op === "remove") {
      // `id` is the message's own, so the profile's comes as `profileId`.
      removeProfile(d.profileId).then(function () { reply({ ok: true }); }).catch(failed);
    } else if (d.type === "profile") {
      failed(new Error("The Browser has no profiles any more."));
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
      closeEditorTab(tab || listTabIds()[0] || "");
    } else if (d.type === "private-window") {
      askPrivate().then(function () {
        if (!hasPrivate) throw new Error("This version of Ducky has no private windows.");
        newPrivateWindow();
        reply({ ok: true });
      }).catch(failed);
    } else if (d.type === "settings") {
      openSettings(d.section, tab).then(function () { reply({ ok: true }); }).catch(failed);
    } else if (d.type === "app") {
      askAppFor(tab, d.name, d.args).then(function (res) { reply({ ok: true, result: res }); }).catch(failed);
    }
  }

  /* ── The same script in Ducky's other windows ─────────────────────────── */

  function post(msg) {
    if (others) others.postMessage(msg);
  }

  if (others) others.onmessage = function (e) {
    var d = e.data || {};
    if (d.seen) Object.assign(seen, d.seen);
    if (d.cleared) dropVisits();
    if (typeof d.show !== "string" || listTabIds().indexOf(d.show) < 0) return;
    if (typeof d.section === "string") openSettings(d.section, d.show);
    else showWindow(d.show, typeof d.sub === "string" ? d.sub : "");
  };

  function attach() {
    // A window of its own has no globe: there this script only answers the Browser's pages.
    if (!inFocus) {
      document.addEventListener("click", onTriggerClick, true);
      document.addEventListener("pointerover", onPointerOver, true);
      document.addEventListener("keydown", onKey, true);
      dropOldSettings();
      askElsewhere();
    }
    window.addEventListener("uefn-plugin-prefs", onPrefsChanged);
    window.addEventListener("message", onPanelMessage);
    window.addEventListener("ducky:browser-settings", onSettingsEvent);
    wrapPanelPush();
    // Pages that loaded before this script: what they asked and said until now reached nobody.
    tell({ type: "hello" });
  }

  var given = {
    history: { read: readHistory, clear: clearHistory },
    openAddress: openAddress,
    newPrivateWindow: newPrivateWindow,
    openSettings: openSettings,
  };

  function cleanup() {
    if (gone) return;
    gone = true;
    dropMenu();
    document.removeEventListener("click", onTriggerClick, true);
    document.removeEventListener("pointerover", onPointerOver, true);
    document.removeEventListener("keydown", onKey, true);
    window.removeEventListener("uefn-plugin-prefs", onPrefsChanged);
    window.removeEventListener("message", onPanelMessage);
    window.removeEventListener("ducky:browser-settings", onSettingsEvent);
    var css = document.getElementById("browser-plugin-boot-css");
    if (css) css.remove();
    if (others) others.close();
    // A newer copy may have put its own in already.
    Object.keys(given).forEach(function (name) {
      if (shared[name] === given[name]) delete shared[name];
    });
  }

  Object.assign(shared, given);
  // An older copy's clean-up may still be in the slot: it runs first.
  var bag = (window.__duckyPluginBootCleanups = window.__duckyPluginBootCleanups || {});
  var before = bag.browser;
  bag.browser = function () {
    if (before) before();
    cleanup();
  };
  attach();
})();
