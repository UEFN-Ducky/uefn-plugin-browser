/**
 * Browser plugin shell.boot — the header button drops down the Browser windows. Each window is a
 * Browser editor tab (`plugin:browser:browser`, `…~<id>`) with its page tabs inside (ui/index.html
 * tab strip). This script keeps what is saved: each window's pages, so a closed window or a restart
 * brings them back. A private window (`…~private<letters>`) keeps nothing. A window of an added
 * profile (`…~u<its six letters><five more>`) has its own logins and its own history.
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

  function isPrivateWindow(tab) {
    return PRIVATE_TAB.test(tab);
  }

  /** The profile a window belongs to: its six letters, "" for the main one. */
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
  //   history {v, rows: [{url, title, at}]}, newest first; an added profile's is history-<id>
  //   profiles {v, main: {name, color}, added: [{id, name, color}]}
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

  /** A Browser page told what it has open now (null: its last page was closed). A private
   *  window leaves nothing behind. */
  function noteWindow(tab, value) {
    if (isPrivateWindow(tab) || (value && isRemoved(profileOf(tab)))) return;
    var was = (tab in unsaved ? unsaved[tab] : windows[tab]) || null;
    if (shape(was, true) === shape(value, true)) return;
    unsaved[tab] = value && { tabs: value.tabs, active: value.active, at: Date.now() };
    if (shape(was) !== shape(value)) moved[tab] = Date.now();
    // A new page's title comes a moment after its address. Later a title alone can wait: some
    // pages count or blink in it all day.
    saveWindowsSoon(Date.now() - (moved[tab] || 0) < 10000 ? 500 : 15000, !value);
  }

  var visits = {};    // history document -> its visits not saved yet, oldest first
  var seen = {};      // pane id -> the visit it is on
  var cleared = {};   // document -> goes up when it is cleared: a save that fails after it stays gone

  /** The document with the history of a profile ("" the main one). */
  function historyKey(profile) {
    return profile ? "history-" + profile : "history";
  }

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
    var was = Object.assign({}, cleared);
    visits = {};
    return Promise.all(Object.keys(now).map(function (key) {
      return changeDoc(key, function (doc) {
        return { rows: withVisits(doc.rows, now[key]) };
      }).catch(function (err) {
        if (mine !== era || was[key] !== cleared[key]) return;
        visits[key] = now[key].concat(visits[key] || []).slice(-HISTORY_MAX);
        throw err;
      });
    }));
  }, function () {});

  /** One visit per page: when it finished loading at a new address (a page load sends six
   *  events). Its title may come after that; one that keeps changing it is not followed. */
  function noteVisit(ev) {
    if (ev.loading || ev.private || !/^https?:\/\//i.test(ev.url || "") || ev.url.length > 4000) return;
    var tab = String(ev.pane_id).split("::")[0];
    if (isPrivateWindow(tab) || isRemoved(profileOf(tab))) return;
    if (/^https?:\/\/(127\.0\.0\.1|localhost|\[::1\])(:|\/|$)/i.test(ev.url) || ev.url.indexOf("/plugin-ui/") >= 0) return;
    var was = seen[ev.pane_id] || {};
    var late = was.url === ev.url;
    var title = String(ev.title || "").slice(0, 200);
    if (late && (was.title === title || Date.now() - was.at > 10000)) return;
    seen[ev.pane_id] = { url: ev.url, title: title, at: late ? was.at : Date.now() };
    var key = historyKey(profileOf(tab));
    (visits[key] = visits[key] || []).push({ url: ev.url, title: title, at: Date.now(), late: late });
    saveHistorySoon(2000);
  }

  /** The history of the profile that window `tab` belongs to; without one the main profile's. */
  function readHistory(tab) {
    var key = historyKey(profileOf(tab || ""));
    return readDoc(key).then(function (doc) { return withVisits(doc.rows, visits[key] || []); });
  }

  function clearHistory(tab) {
    return clearHistoryOf(profileOf(tab || ""));
  }

  function clearHistoryOf(profile) {
    var key = historyKey(profile);
    delete visits[key];
    cleared[key] = (cleared[key] || 0) + 1;
    return changeDoc(key, function () { return { rows: [] }; });
  }

  /* ── What this app can do ─────────────────────────────────────────────── */

  var features = [];   // "profiles", "extensions"; an app without them doesn't say any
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

  function hasProfiles() {
    return features.indexOf("profiles") >= 0;
  }

  /* ── Profiles ─────────────────────────────────────────────────────────── */

  var COLORS = ["#f5c451", "#5b9dff", "#6dcea0", "#b48cff", "#ff7a7a", "#ff9f5a", "#4fd0d8", "#f08cc8"];
  var NAME_MAX = 40;
  var people = null;          // the profiles as last read or saved, the main one first
  var tabOf = new WeakMap();  // a Browser page's window -> its editor tab, as the page said
  // A pop-out Ducky window runs this script too: it hears here that the profiles changed.
  var others = window.BroadcastChannel ? new BroadcastChannel("browser-plugin-profiles") : null;

  function cleanName(name) {
    return typeof name === "string" ? name.trim().slice(0, NAME_MAX) : "";
  }

  function cleanColor(color) {
    return /^#[0-9a-f]{6}$/i.test(color) ? color.toLowerCase() : "";
  }

  /** The document as one list. The main profile is there from the start. */
  function listOf(doc) {
    var main = doc.main || {};
    return [{ id: "", name: main.name || "Personal", color: main.color || COLORS[0] }].concat(doc.added || []);
  }

  function docOf(list) {
    return { main: { name: list[0].name, color: list[0].color }, added: list.slice(1) };
  }

  /** What the pages and the globe's list show: nothing on an app without profiles. */
  function profileList() {
    return hasProfiles() && people ? people : [];
  }

  function profileById(id) {
    return profileList().filter(function (p) { return p.id === id; })[0] || null;
  }

  /** A window of such a profile is still there, but the profile is not. */
  function isRemoved(id) {
    return !!id && profileList().length > 0 && !profileById(id);
  }

  function keepProfiles(list) {
    people = list;
    // Removed in another Ducky window, or another account's: its windows have nothing to show.
    listTabIds().forEach(function (tab) {
      if (isRemoved(profileOf(tab))) closeEditorTab(tab);
    });
  }

  function readProfiles() {
    return askFeatures().then(function () {
      if (!hasProfiles()) return;
      var mine = era;
      return inTurn("profiles", function () { return readDoc("profiles"); }).then(function (doc) {
        if (mine !== era) throw new Error("the account changed");
        keepProfiles(listOf(doc));
      });
    });
  }

  /** Every page hears of the profiles, each with its own, and of what the app can do. */
  function tellProfiles() {
    pages().forEach(function (f) {
      if (!tabOf.has(f.contentWindow)) return; // still starting: its `load` brings them
      f.contentWindow.postMessage({
        channel: CHANNEL, type: "profiles", profile: profileOfPage(tabOf.get(f.contentWindow)), profiles: profileList(),
        features: abilities(),
      }, "*");
    });
  }

  function profileOfPage(tab) {
    return profileById(profileOf(tab)) || listOf({})[0];
  }

  /** Let `change` alter the list, save it and tell everybody. */
  function changeProfiles(change) {
    var mine = era;
    return changeDoc("profiles", function (doc) {
      var list = listOf(doc);
      return docOf(change(list) || list);
    }).then(function (doc) {
      if (mine !== era) throw new Error("the account changed");
      keepProfiles(listOf(doc));
      tellProfiles();
      if (others) others.postMessage("changed");
    });
  }

  if (others) others.onmessage = function () {
    readProfiles().then(tellProfiles).catch(function () {}); // the next `load` reads them again
  };

  /** "Profile 2", or the first number after it that is free. */
  function freeName(list) {
    for (var n = 2; ; n++) {
      var name = "Profile " + n;
      if (!list.some(function (p) { return p.name === name; })) return name;
    }
  }

  /** The first colour no profile has; with all of them taken they start over. */
  function freeColor(list) {
    return COLORS.filter(function (c) {
      return !list.some(function (p) { return p.color === c; });
    })[0] || COLORS[list.length % COLORS.length];
  }

  function addProfile(name, color) {
    var made = null;
    return changeProfiles(function (list) {
      var id = randomLetters(6);
      while (list.some(function (p) { return p.id === id; })) id = randomLetters(6);
      made = { id: id, name: cleanName(name) || freeName(list), color: cleanColor(color) || freeColor(list) };
      return list.concat(made);
    }).then(function () { return made; });
  }

  /** A new name, a new colour or both; what isn't given stays. */
  function changeProfile(id, name, color) {
    var made = null;
    return changeProfiles(function (list) {
      return list.map(function (p) {
        if (p.id !== id) return p;
        made = { id: id, name: cleanName(name) || p.name, color: cleanColor(color) || p.color };
        return made;
      });
    }).then(function () {
      if (!made) throw new Error("This profile was removed.");
      return made;
    });
  }

  /** Show a profile: its newest open window, else its newest saved one, else a new one. */
  function openProfile(id) {
    var p = profileById(id);
    if (!p) return Promise.reject(new Error("This profile was removed."));
    return readWindows().catch(function () {}).then(function () {
      var win = browserWindows().filter(function (w) { return !w.private && profileOf(w.tab) === id; })[0];
      if (win) showWindow(win.tab, "");
      else newWindow(id);
      return p;
    });
  }

  /** The app asks the person, then drops the profile's logins; only then it goes here too. */
  function removeProfile(id) {
    var p = profileById(id);
    if (!id) return Promise.reject(new Error("The first profile can't be removed."));
    if (!p) return Promise.reject(new Error("This profile was removed."));
    var mine = era;
    return Promise.resolve().then(function () {
      return window.pywebview.api.browser_pane_logins("profile_remove", JSON.stringify({ profile: id }));
    }).then(function (res) {
      if (!res || res.ok !== true) throw new Error((res && res.error) || "Ducky didn't answer");
      if (mine !== era) throw new Error("the account changed");
      return changeProfiles(function (list) {
        return list.filter(function (q) { return q.id !== id; });
      });
    }).then(function () {
      Object.keys(unsaved).forEach(function (tab) {
        if (profileOf(tab) === id) delete unsaved[tab];
      });
      return Promise.all([
        changeDoc("windows", function (doc) {
          var left = Object.assign({}, doc.windows);
          Object.keys(left).forEach(function (tab) {
            if (profileOf(tab) === id) delete left[tab];
          });
          return { windows: left };
        }).then(keepWindows),
        clearHistoryOf(id),
      ]);
    }).then(function () { return p; });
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
    visits = {};
    people = null;
    tell({ type: "account", keep: was === "" });
  }

  /* ── Windows: the header button's list ─────────────────────────────────── */

  var menuEl = null;
  var menuNote = "";

  /** Every window: the open ones and the saved ones, newest first. A private window is only
   *  ever an open one. */
  function browserWindows() {
    var all = Object.assign({}, windows, unsaved);
    var open = listTabIds();
    var out = [];
    Object.keys(all).forEach(function (tab) {
      var v = all[tab];
      if (tab.indexOf(TAB_PREFIX) !== 0 || isPrivateWindow(tab) || !v || !Array.isArray(v.tabs) || !v.tabs.length) return;
      // A closed window of a profile that is gone, or that this app would open with the main one's logins.
      if (profileOf(tab) && !profileById(profileOf(tab)) && open.indexOf(tab) < 0) return;
      out.push({ tab: tab, tabs: v.tabs, active: v.active, at: +v.at || 0, open: open.indexOf(tab) >= 0 });
    });
    open.forEach(function (tab) {
      if (out.some(function (w) { return w.tab === tab; })) return;
      out.push({ tab: tab, tabs: [], at: Date.now(), open: true, private: isPrivateWindow(tab) });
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

  function newWindow(profile) {
    closeMenu();
    openWindow(TAB_PREFIX + "~" + (profile ? "u" + profile + randomLetters(5) : randomLetters(6)));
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
   *  Nobody waits long for an app that is busy with the logins: the saved tabs come with this
   *  answer (Dec 24 2026). A late one still reaches the pages. */
  function askPrivate() {
    if (hasPrivate) return Promise.resolve();
    var late = false;
    return Promise.race([
      Promise.resolve().then(function () {
        return window.pywebview.api.browser_pane_logins("state");
      }).then(function (st) {
        hasPrivate = !!st;
        if (late && hasPrivate) tellProfiles();
      }, function () {}),
      new Promise(function (go) { setTimeout(function () { late = true; go(); }, 3000); }),
    ]);
  }

  /** What the Browser's pages may offer: what the app says it can do, and "private" windows. */
  function abilities() {
    return hasPrivate ? features.concat("private") : features;
  }

  /** Open `url` in a new page tab of the first open window of the main profile, never of a private one. */
  function openAddress(url) {
    var tab = listTabIds().filter(function (id) { return !isPrivateWindow(id) && !profileOf(id); })[0];
    if (tab && typeof window.__uefnPanelPush === "function") {
      window.__uefnPanelPush({ type: "browser_pane_new_window", pane_id: tab, url: url });
    }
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

  /** A profile's colour and name, at the end of a row. */
  function profileChip(p) {
    var chip = document.createElement("span");
    chip.className = "browser-win-profile";
    chip.style.setProperty("--profile", p.color);
    chip.textContent = p.name;
    return chip;
  }

  function openMenuAt(btn) {
    closeMenu();
    ensureCss();
    warm();
    var wins = browserWindows();
    var many = profileList().length > 1;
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
      var name = w.private ? "Private window" : w.tabs.length ? pageName(active) : "Browser";
      var cls = "browser-win-head" + (w.open ? " is-open" : "") + (w.private ? " is-private" : "");
      var head = menuRow(cls, name, function () {
        showWindow(w.tab, "");
      });
      head.setAttribute("data-win", w.tab);
      var count = document.createElement("span");
      count.className = "browser-win-count";
      count.textContent = w.open ? (w.tabs.length > 1 ? w.tabs.length + " tabs" : "open") : "closed";
      var owner = many && !w.private && profileById(profileOf(w.tab));
      if (owner) head.appendChild(profileChip(owner));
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
    if (many) profileList().forEach(function (p) {
      var row = menuRow("browser-win-new", "+ New window", function () { newWindow(p.id); });
      row.title = "New window: " + p.name;
      row.setAttribute("data-profile", p.id);
      row.appendChild(profileChip(p));
      menuEl.appendChild(row);
    });
    else menuEl.appendChild(menuRow("browser-win-new", "+ New browser window", function () { newWindow(""); }));
    if (hasPrivate) menuEl.appendChild(menuRow("browser-win-private", "+ New private window", newPrivateWindow));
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
    var asked = Promise.all([askPrivate(), readProfiles().catch(function () {})]);
    // Read again (another Ducky window may have changed them), but the list never waits long.
    Promise.race([
      readWindows().then(function () {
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
      if (!note && !browserWindows().length && profileList().length < 2) return openBrowser();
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
      ".browser-header-badge{pointer-events:none;}" +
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
      ".browser-win-head.is-private::before{background:var(--purple, #b48cff);}" +
      ".browser-win-page{padding-left:23px;color:var(--text-muted,#aaa);}" +
      ".browser-win-page.is-active{color:var(--text-primary,#ddd);}" +
      ".browser-win-count{font-size:10px;font-weight:400;color:var(--text-muted,#888);}" +
      ".browser-win-profile{display:flex;align-items:center;gap:4px;max-width:90px;font-size:10px;font-weight:400;" +
      "overflow:hidden;white-space:nowrap;color:var(--text-muted,#aaa);}" +
      ".browser-win-profile::before{content:'';width:8px;height:8px;border-radius:50%;flex-shrink:0;background:var(--profile);}" +
      ".browser-win-forget{padding:0 4px;border-radius:4px;color:var(--text-muted,#888);font-size:14px;line-height:1;}" +
      ".browser-win-forget:hover{background:rgba(255,255,255,.1);color:var(--text-primary,#ddd);}" +
      ".browser-win-new,.browser-win-private{color:var(--accent, #f5c451);}" +
      ".browser-win-note{margin:0;padding:6px 8px;font-size:11px;color:#ffb4b4;}";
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
      var page = pages().filter(function (f) { return tabOf.get(f.contentWindow) === tab; })[0];
      if (page && loaded.has(page.contentWindow)) tellSection(page.contentWindow, section);
      else sections[tab] = section;
      showWindow(tab, "");
    }
    function newest() {
      return browserWindows().filter(function (w) { return !w.private; })[0];
    }
    if (from && !isPrivateWindow(from) && listTabIds().indexOf(from) >= 0) return Promise.resolve(show(from));
    var win = newest();
    if (win && win.open) return Promise.resolve(show(win.tab));
    return Promise.race([
      Promise.all([readWindows(), readProfiles()]).catch(function () {}),
      new Promise(function (yes) { setTimeout(yes, 1000); }),
    ]).then(function () {
      var saved = newest();
      show(saved ? saved.tab : TAB_PREFIX);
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
    "state", "unlock", "setup", "lock", "fresh", "forget", "accounts", "account_add", "account_remove",
    "extensions", "extension_add", "extension_set", "extension_remove", "extension_update",
  ];
  var APP_METHODS = [
    "browser_pane_logins", "browser_clear_browsing_data", "browser_runtime_info", "browser_site_security",
    "browser_sites_list", "browser_site_remove",
  ];

  /** Call an app method for the page in window `tab`. Extensions and clearing always mean that
   *  window's own profile. No time limit: some of these wait for the person. */
  function askAppFor(tab, name, args) {
    args = Array.isArray(args) ? args.slice() : [];
    var known = APP_METHODS.indexOf(name) >= 0 &&
      (name !== "browser_pane_logins" || LOGIN_ACTIONS.indexOf(args[0]) >= 0);
    if (!known) return Promise.reject(new Error("The Browser's pages may not ask for that."));
    return askFeatures().then(function () {
      if (name === "browser_pane_logins" && args[0].indexOf("extension") === 0) {
        var given = args[1] ? JSON.parse(args[1]) : {};
        args = [args[0], JSON.stringify(Object.assign({}, given, { profile: profileOf(tab) }))];
      } else if (name === "browser_clear_browsing_data") {
        // Without a kind the app clears everything, and today's app takes no profile.
        if (typeof args[0] !== "string" || !args[0]) throw new Error("The page didn't say what to clear.");
        args = hasProfiles() ? [args[0], profileOf(tab)] : [args[0]];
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

  /** What the Browser's pages say and ask. */
  function onPanelMessage(e) {
    var d = e.data;
    if (!d || d.channel !== CHANNEL) return;
    if (!pages().some(function (f) { return f.contentWindow === e.source; })) return;
    var tab = typeof d.tab === "string" && d.tab.indexOf(TAB_PREFIX) === 0 ? d.tab : "";
    var source = e.source; // the event forgets it once that page is closed
    if (tab) tabOf.set(source, tab);
    function reply(msg) {
      source.postMessage(Object.assign({ channel: CHANNEL, id: d.id }, msg), "*");
    }
    function failed(err) {
      reply({ ok: false, error: err.message });
    }
    if (d.type === "load") {
      var off = cacheCall("plugin_cache_get", "shield");
      off.catch(function () {});
      var known = Promise.all([readProfiles(), askPrivate()]);
      known.catch(function () {});
      readWindows().then(function () { return known; }).then(function () { return off; }).then(function (doc) {
        // Empty, as for most people: once more, now that the windows could surely be read.
        return doc.v ? doc : cacheCall("plugin_cache_get", "shield");
      }).then(function (shield) {
        if (isRemoved(profileOf(tab))) throw new Error("This profile was removed.");
        var win = Object.assign({}, windows, unsaved)[tab] || null;
        if (win && wanted[tab]) win = Object.assign({}, win, { active: wanted[tab] });
        delete wanted[tab];
        // Its pages load again as they were: no new visits.
        (win ? win.tabs : []).forEach(function (t) { seen[tab + "::" + t.id] = { url: t.url, at: 0 }; });
        reply({
          ok: true, window: win, shield: shield.off || [],
          profile: profileOfPage(tab), profiles: profileList(), features: abilities(),
        });
        loaded.add(source);
        if (tab in sections) tellSection(source, sections[tab]);
        delete sections[tab];
      }).catch(failed);
    } else if (d.type === "history") {
      readHistory(tab).then(function (rows) { reply({ ok: true, rows: rows }); }).catch(failed);
    } else if (d.type === "clear-history") {
      clearHistory(tab).then(function () { reply({ ok: true }); }).catch(failed);
    } else if (d.type === "profile") {
      readProfiles().then(function () {
        if (!hasProfiles()) throw new Error("This version of Ducky has no profiles.");
        // `id` is the message's own, so the profile's comes as `profileId`.
        var id = d.profileId;
        if (d.op === "add") return addProfile(d.name, d.color);
        if (typeof id !== "string") throw new Error("The page didn't say which profile.");
        if (d.op === "change") return changeProfile(id, d.name, d.color);
        if (d.op === "open") return openProfile(id);
        if (d.op === "remove") return removeProfile(id);
        throw new Error("The Browser doesn't know that.");
      }).then(function (p) { reply({ ok: true, profile: p }); }).catch(failed);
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

  function attach() {
    document.addEventListener("click", onTriggerClick, true);
    document.addEventListener("pointerover", onPointerOver, true);
    document.addEventListener("keydown", onKey, true);
    window.addEventListener("uefn-plugin-prefs", onPrefsChanged);
    window.addEventListener("message", onPanelMessage);
    window.addEventListener("ducky:browser-settings", onSettingsEvent);
    wrapPanelPush();
    dropOldSettings();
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
    closeMenu();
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
