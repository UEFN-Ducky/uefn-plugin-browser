/**
 * Browser plugin shell.boot — the Browser's settings window, in Ducky's own window. Opens on
 * `ducky:browser-settings` (detail.section) and `shared.openSettings(section)`.
 */
(function () {
  "use strict";

  var shared = window.__duckyBrowserPlugin = window.__duckyBrowserPlugin || {};
  // A newer copy of this script takes over: the older one lets go first.
  if (typeof shared.settingsGone === "function") shared.settingsGone();

  var PLUGIN_ID = "browser";
  var HOMEPAGE_DEFAULT = "https://uefnducky.org";
  var CSS_ID = "browser-plugin-settings-css";
  var SECTIONS = ["general", "logins", "history", "privacy", "site", "security"];

  var SEARCH_OPTIONS = [
    { value: "duckduckgo", label: "DuckDuckGo" },
    { value: "google", label: "Google" },
    { value: "bing", label: "Bing" },
    { value: "custom", label: "Custom URL template" },
  ];
  var SLEEP_OPTIONS = [
    { value: 1, label: "1 hour" },
    { value: 4, label: "4 hours" },
    { value: 0, label: "Never" },
  ];

  var host = window.__duckyPluginHost && window.__duckyPluginHost.forPlugin
    ? window.__duckyPluginHost.forPlugin(PLUGIN_ID)
    : null;

  var el = null;          // the open window
  var searchChoice = null;
  var logins = null;      // what loginSections gave
  var shown = null;       // the settings as the window showed them when it opened

  function prefs() {
    return (host && host.prefs && host.prefs.get()) || {};
  }

  function setPrefs(patch) {
    if (host && host.prefs) host.prefs.set(patch);
  }

  function api() {
    return (window.pywebview && window.pywebview.api) || null;
  }

  /** An app method's answer, or null when this app doesn't have it or it failed. */
  function ask(name, args) {
    var a = api();
    if (!a || typeof a[name] !== "function") return Promise.resolve(null);
    return Promise.resolve()
      .then(function () { return a[name].apply(a, args || []); })
      .catch(function () { return null; });
  }

  /** Settings no longer used: gone from the prefs once, so nothing reads them by mistake. An app
   *  without `browser_pane_logins` still keeps logins by them: there they stay until it is updated. */
  function dropOldSettings() {
    var p = prefs();
    var patch = {};
    ["keepLogins", "enableCdp"].forEach(function (id) {
      if (p[id] !== undefined && p[id] !== null) patch[id] = null;
    });
    if (!Object.keys(patch).length) return;
    ask("browser_pane_logins", ["state"]).then(function (known) {
      if (known) setPrefs(patch);
    });
  }

  function setBrowserCover(on) {
    if (typeof window.__duckySetBrowserUiCover === "function") {
      window.__duckySetBrowserUiCover(!!on);
      return;
    }
    // Hosts without a cover: the native pages are drawn over everything, so they hide.
    if (!on) return;
    ask("browser_pane_list").then(function (res) {
      var a = api();
      (res && res.panes ? res.panes : []).forEach(function (p) {
        if (p && p.pane_id && typeof a.browser_pane_set_bounds === "function") {
          a.browser_pane_set_bounds(p.pane_id, 0, 0, 0, 0, 0, 0, false);
        }
      });
    });
  }

  /* ── The window ───────────────────────────────────────────────────── */

  function currentSettings() {
    var p = prefs();
    var home = typeof p.homepage === "string" && p.homepage.trim() ? p.homepage.trim() : HOMEPAGE_DEFAULT;
    var engine = typeof p.searchEngine === "string" && p.searchEngine ? p.searchEngine : "duckduckgo";
    var sleep = p.sleepAfter === 4 || p.sleepAfter === 0 ? p.sleepAfter : 1;
    return {
      homepage: home,
      searchEngine: engine,
      searchCustom: typeof p.searchCustom === "string" ? p.searchCustom : "",
      sleepAfter: sleep,
    };
  }

  function section(id, title, body) {
    return '<section class="browser-settings-section" id="bs-sec-' + id + '" data-section="' + id + '">' +
      "<h3>" + title + "</h3>" + body + "</section>";
  }

  function kv(label, id) {
    return '<div class="browser-settings-kv" id="' + id + '-row" hidden><span>' + label + "</span><strong id=\"" + id + "\"></strong></div>";
  }

  function markup(withLogins) {
    var sleep = SLEEP_OPTIONS.map(function (o) {
      return '<option value="' + o.value + '">' + o.label + "</option>";
    }).join("");
    return '<div class="browser-settings-modal" role="dialog" aria-label="Browser settings">' +
      '<header class="browser-settings-head"><h2>Browser settings</h2>' +
      '<button type="button" class="icon-btn browser-settings-close" aria-label="Close">×</button></header>' +
      '<div class="browser-settings-body">' +
      section("general", "General",
        '<label class="browser-settings-field"><span>Homepage</span>' +
        '<input type="text" id="bs-home" spellcheck="false" /></label>' +
        '<div class="browser-settings-field"><span>Search engine</span>' +
        '<div id="bs-search" class="browser-settings-choice"></div></div>' +
        '<label class="browser-settings-field browser-settings-custom" hidden><span>Search URL (use %s)</span>' +
        '<input type="text" id="bs-search-custom" spellcheck="false" placeholder="https://example.com/search?q=%s" /></label>' +
        '<label class="browser-settings-field"><span>Unload pages I haven\'t used for</span>' +
        '<select id="bs-sleep">' + sleep + "</select></label>") +
      (withLogins ? '<div id="bs-logins" data-section="logins"></div>' : "") +
      section("history", "History",
        '<div class="browser-settings-history" id="bs-history"></div>' +
        '<div class="browser-settings-actions">' +
        '<button type="button" class="browser-settings-btn" id="bs-clear-history">Clear history</button></div>') +
      section("privacy", "Privacy and data",
        '<p class="browser-settings-hint" id="bs-disk"></p>' +
        '<div class="browser-settings-actions">' +
        '<button type="button" class="browser-settings-btn" id="bs-clear-cache">Clear cache</button>' +
        '<button type="button" class="browser-settings-btn" id="bs-clear-cookies">Clear cookies</button>' +
        '<button type="button" class="browser-settings-btn danger" id="bs-clear-all">Clear all</button></div>' +
        '<p class="browser-settings-status" id="bs-status"></p>') +
      section("site", "This site",
        '<div class="browser-settings-secure" id="bs-site">' +
        kv("Status", "bs-site-status") + kv("Certificate", "bs-site-cert") +
        kv("Host", "bs-site-host") + kv("Cookies", "bs-site-cookies") + "</div>" +
        '<p class="browser-settings-hint" id="bs-site-detail"></p>') +
      section("security", "Security and engine",
        '<div class="browser-settings-secure" id="bs-secure">' +
        kv("Engine", "bs-engine") + kv("Version", "bs-chrome") + "</div>" +
        '<p class="browser-settings-note" id="bs-newer" hidden></p>' +
        '<ul class="browser-settings-prot" id="bs-prot"></ul>' +
        '<p class="browser-settings-mono" id="bs-profile"></p>' +
        '<p class="browser-settings-mono" id="bs-ua"></p>') +
      "</div>" +
      '<footer class="browser-settings-foot"><p class="browser-settings-say" id="bs-say"></p>' +
      '<button type="button" class="browser-settings-btn primary" id="bs-save">Save</button></footer></div>';
  }

  function $(sel) {
    return el && el.querySelector(sel);
  }

  function openSettings(where) {
    if (el) closeSettings();
    setBrowserCover(true);
    try {
      build();
      goTo(where);
    } catch (err) {
      console.warn("[browser] settings open failed", err);
      closeSettings();
    }
  }

  function build() {
    shown = currentSettings();
    var mountLogins = typeof shared.loginSections === "function";
    el = document.createElement("div");
    el.className = "browser-settings-overlay no-drag";
    el.innerHTML = markup(mountLogins);
    ensureCss();
    document.body.appendChild(el);

    $("#bs-home").value = shown.homepage;
    $("#bs-search-custom").value = shown.searchCustom;
    $("#bs-sleep").value = String(shown.sleepAfter);
    mountSearch(shown.searchEngine);
    if (mountLogins) {
      try {
        logins = shared.loginSections($("#bs-logins"), say);
      } catch (err) {
        console.warn("[browser] logins section failed", err);
        logins = null;
      }
    }

    $(".browser-settings-close").addEventListener("click", closeSettings);
    el.addEventListener("click", function (e) {
      if (e.target === el) closeSettings();
    });
    $("#bs-save").addEventListener("click", save);
    $("#bs-clear-history").addEventListener("click", function () {
      clearHistory().then(function () { status("History cleared."); }, function (err) {
        status("History couldn't be cleared: " + err.message);
      });
    });
    $("#bs-clear-cache").addEventListener("click", function () { clearData("cache"); });
    $("#bs-clear-cookies").addEventListener("click", function () { clearData("cookies"); });
    $("#bs-clear-all").addEventListener("click", function () { clearData("all"); });

    loadHistory();
    loadEngine();
    loadSite();
  }

  /** Scroll to a section ("logins" is the place loginSections draws into). */
  function goTo(where) {
    if (!el || SECTIONS.indexOf(where) < 0) return;
    var target = el.querySelector('[data-section="' + where + '"]');
    if (!target) return;
    target.classList.add("is-target");
    if (target.scrollIntoView) target.scrollIntoView({ block: "start" });
  }

  function closeSettings() {
    var wasOpen = !!el;
    if (searchChoice) {
      try { searchChoice.unmount(); } catch (_) {}
      searchChoice = null;
    }
    if (logins && typeof logins.unmount === "function") {
      try { logins.unmount(); } catch (_) {}
    }
    logins = null;
    if (el && el.parentNode) el.parentNode.removeChild(el);
    el = null;
    // Only a cover this window put up: lifting another's would show pages under it.
    if (wasOpen) setBrowserCover(false);
  }

  function say(text) {
    var line = $("#bs-say");
    if (line) line.textContent = text || "";
  }

  function status(text) {
    var line = $("#bs-status");
    if (line) line.textContent = text || "";
  }

  /** Only what the person changed: an untouched setting keeps following the default. */
  function save() {
    var now = {
      homepage: $("#bs-home").value.trim() || HOMEPAGE_DEFAULT,
      searchEngine: shown.searchEngineNow || shown.searchEngine,
      searchCustom: $("#bs-search-custom").value.trim(),
      sleepAfter: Number($("#bs-sleep").value),
    };
    var patch = {};
    Object.keys(now).forEach(function (id) {
      if (now[id] !== shown[id]) patch[id] = now[id];
    });
    if (logins && typeof logins.changes === "function") {
      try {
        Object.assign(patch, logins.changes() || {});
      } catch (err) {
        console.warn("[browser] logins changes failed", err);
      }
    }
    if (Object.keys(patch).length) setPrefs(patch);
    closeSettings();
  }

  function mountSearch(value) {
    var mount = $("#bs-search");
    var customRow = $(".browser-settings-custom");
    function pick(next) {
      shown.searchEngineNow = String(next || "duckduckgo");
      customRow.hidden = shown.searchEngineNow !== "custom";
    }
    customRow.hidden = value !== "custom";
    var mountFn = (host && host.mountChoiceDropdown) ||
      (window.__duckyPluginHost && window.__duckyPluginHost.mountChoiceDropdown);
    if (mountFn) {
      searchChoice = mountFn(mount, {
        mode: "radio",
        value: value,
        options: SEARCH_OPTIONS,
        size: "compact",
        "aria-label": "Search engine",
        className: "browser-settings-search-choice",
        onChange: pick,
      });
      return;
    }
    var select = document.createElement("select");
    select.id = "bs-search-select";
    select.setAttribute("aria-label", "Search engine");
    SEARCH_OPTIONS.forEach(function (o) {
      var opt = document.createElement("option");
      opt.value = o.value;
      opt.textContent = o.label;
      select.appendChild(opt);
    });
    select.value = value;
    select.addEventListener("change", function () { pick(select.value); });
    mount.appendChild(select);
  }

  /* ── History ──────────────────────────────────────────────────────── */

  function history() {
    return shared.history && typeof shared.history.read === "function" ? shared.history : null;
  }

  function loadHistory() {
    var h = history();
    if (!h) return renderHistory([], "History can't be read yet.");
    Promise.resolve().then(h.read).then(function (rows) {
      renderHistory(Array.isArray(rows) ? rows : []);
    }, function (err) {
      renderHistory([], "History can't be read yet: " + ((err && err.message) || err));
    });
  }

  function clearHistory() {
    var h = history();
    if (!h || typeof h.clear !== "function") return Promise.reject(new Error("Ducky is still starting"));
    return Promise.resolve().then(h.clear).then(function () { renderHistory([]); });
  }

  function renderHistory(rows, why) {
    var box = $("#bs-history");
    if (!box) return;
    box.innerHTML = "";
    if (!rows.length) {
      var p = document.createElement("p");
      p.className = "browser-settings-hint";
      p.textContent = why || "No history yet.";
      box.appendChild(p);
      return;
    }
    rows.slice(0, 80).forEach(function (h) {
      var row = document.createElement("button");
      row.type = "button";
      row.className = "browser-settings-hist-row";
      row.innerHTML = '<span class="browser-settings-hist-title"></span><span class="browser-settings-hist-url"></span>';
      row.querySelector(".browser-settings-hist-title").textContent = h.title || h.url;
      row.querySelector(".browser-settings-hist-url").textContent = h.url;
      row.addEventListener("click", function () {
        closeSettings();
        if (typeof shared.openAddress === "function") shared.openAddress(h.url);
      });
      box.appendChild(row);
    });
  }

  /* ── Clearing ─────────────────────────────────────────────────────── */

  var CLEARED = {
    cache: "Cache cleared.",
    cookies: "Cookies cleared. Sites will ask you to sign in again.",
    all: "All browsing data cleared.",
  };

  /** The app asks the person itself before cookies or everything go. */
  function clearData(kind) {
    var a = api();
    if (!a || typeof a.browser_clear_browsing_data !== "function") {
      status("This version of Ducky can't clear browsing data.");
      return;
    }
    status("Clearing…");
    ask("browser_clear_browsing_data", [kind]).then(function (res) {
      if (!el) return;
      if (res && res.ok) {
        if (kind !== "all") return done();
        return clearHistory().then(done, function (err) {
          status("Browsing data cleared, but history couldn't be: " + err.message);
        });
      }
      var error = (res && res.error) || "Ducky didn't answer";
      status(error === "cancelled" ? "Nothing was cleared." : "Couldn't clear: " + error);
    });
    function done() {
      status(CLEARED[kind]);
      loadEngine();
    }
  }

  /* ── What the engine says ─────────────────────────────────────────── */

  function fill(id, text) {
    var value = $("#" + id);
    var row = $("#" + id + "-row");
    if (!value) return;
    value.textContent = text || "";
    if (row) row.hidden = !text;
  }

  /** 0: the app has only just begun to count, so ask once more in a moment. */
  function sayDisk(mb, again) {
    var line = $("#bs-disk");
    if (!line) return;
    line.textContent = mb > 0 ? "The Browser keeps about " + mb + " MB on this PC." : "";
    if (mb === 0 && again) {
      setTimeout(function () {
        ask("browser_runtime_info").then(function (res) { if (res) sayDisk(res.disk_mb, false); });
      }, 1500);
    }
  }

  function loadEngine() {
    ask("browser_runtime_info").then(function (res) {
      if (!el || !res) return;
      fill("bs-engine", res.engine);
      var major = res.chrome_major ? "Chromium " + res.chrome_major : "";
      fill("bs-chrome", [major, res.browser_version].filter(Boolean).join(" · "));
      var prot = $("#bs-prot");
      prot.innerHTML = "";
      (Array.isArray(res.protections) ? res.protections : []).forEach(function (line) {
        var li = document.createElement("li");
        li.textContent = String(line);
        prot.appendChild(li);
      });
      $("#bs-profile").textContent = res.user_data_dir ? "Profile: " + res.user_data_dir : "";
      $("#bs-ua").textContent = res.user_agent ? "User agent: " + res.user_agent : "";
      var newer = $("#bs-newer");
      newer.hidden = !res.newer_engine;
      newer.textContent = res.newer_engine
        ? "A newer browser engine is ready. Close the Browser's pages to use it."
        : "";
      sayDisk(res.disk_mb, true);
    });
  }

  function loadSite() {
    ask("browser_site_security", [""]).then(function (res) {
      if (!el) return;
      var site = (res && res.site) || {};
      fill("bs-site-status", site.headline || "No page is open.");
      fill("bs-site-cert", site.certificate);
      fill("bs-site-host", site.host || site.url);
      fill("bs-site-cookies", typeof site.cookie_count === "number"
        ? site.cookie_count + " cookie" + (site.cookie_count === 1 ? "" : "s")
        : "");
      $("#bs-site-detail").textContent = site.detail || "";
    });
  }

  /* ── Styles ───────────────────────────────────────────────────────── */

  function ensureCss() {
    if (document.getElementById(CSS_ID)) return;
    var style = document.createElement("style");
    style.id = CSS_ID;
    style.textContent =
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
      ".browser-settings-section{margin-bottom:18px;scroll-margin-top:8px;}" +
      ".browser-settings-section h3{margin:0 0 8px;font-size:12px;text-transform:uppercase;" +
      "letter-spacing:.04em;color:var(--text-muted,#999);}" +
      ".browser-settings-section.is-target h3{color:var(--accent, #f5c451);}" +
      ".browser-settings-field{display:flex;flex-direction:column;gap:4px;margin-bottom:8px;font-size:12px;}" +
      ".browser-settings-check{display:flex;align-items:center;gap:8px;margin:0 0 8px;font-size:12px;cursor:pointer;}" +
      ".browser-settings-check input{flex:none;margin:0;}" +
      ".browser-settings-site{flex-direction:row;align-items:center;justify-content:space-between;}" +
      ".browser-settings-field[hidden],.browser-settings-check[hidden],.browser-settings-kv[hidden]," +
      ".browser-settings-note[hidden]{display:none;}" +
      ".browser-settings-field>span{color:var(--text-muted,#999);}" +
      ".browser-settings-field input,.browser-settings-field select,.browser-settings-choice select{height:30px;padding:0 10px;" +
      "border-radius:6px;border:1px solid var(--border, rgba(255,255,255,.12));background:rgba(255,255,255,.04);" +
      "color:inherit;font:inherit;width:100%;}" +
      ".browser-settings-field option,.browser-settings-choice option{background:var(--dropdown-bg, #1a1a1e);}" +
      ".browser-settings-choice,.browser-settings-search-choice{width:100%;max-width:none;}" +
      ".browser-settings-search-choice .choice-dropdown{width:100%;max-width:none;}" +
      ".browser-settings-hint{margin:0 0 8px;font-size:12px;color:var(--text-muted,#999);line-height:1.4;}" +
      ".browser-settings-hint:empty{display:none;}" +
      ".browser-settings-note{margin:0 0 8px;font-size:12px;color:var(--accent, #f5c451);line-height:1.4;}" +
      ".browser-settings-mono{margin:0 0 6px;font-size:11px;font-family:var(--font-mono,ui-monospace,monospace);" +
      "word-break:break-all;color:var(--text-muted,#999);}" +
      ".browser-settings-mono:empty{display:none;}" +
      ".browser-settings-secure{display:flex;flex-direction:column;gap:6px;margin-bottom:10px;" +
      "padding:10px;border:1px solid var(--border-subtle, rgba(255,255,255,.08));border-radius:8px;" +
      "background:rgba(109,206,160,.06);}" +
      ".browser-settings-kv{display:flex;justify-content:space-between;gap:12px;font-size:12px;}" +
      ".browser-settings-kv span{color:var(--text-muted,#999);flex-shrink:0;}" +
      ".browser-settings-kv strong{font-weight:600;text-align:right;word-break:break-word;}" +
      ".browser-settings-prot{margin:8px 0;padding-left:18px;font-size:11px;color:var(--text-muted,#999);line-height:1.45;}" +
      ".browser-settings-prot:empty{display:none;}" +
      ".browser-settings-prot li{margin-bottom:4px;}" +
      ".browser-settings-history{max-height:180px;overflow:auto;border:1px solid var(--border-subtle, rgba(255,255,255,.08));" +
      "border-radius:6px;margin-bottom:8px;}" +
      ".browser-settings-history .browser-settings-hint{margin:8px 10px;}" +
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
      "display:flex;align-items:center;justify-content:flex-end;gap:12px;}" +
      ".browser-settings-say{flex:1;margin:0;font-size:11px;color:var(--text-muted,#999);}";
    document.head.appendChild(style);
  }

  /* ── Start and clean-up ───────────────────────────────────────────── */

  function onOpenEvent(e) {
    openSettings(e && e.detail && e.detail.section);
  }

  function onKey(e) {
    if (e.key === "Escape" && el) closeSettings();
  }

  function cleanup() {
    closeSettings();
    window.removeEventListener("ducky:browser-settings", onOpenEvent);
    document.removeEventListener("keydown", onKey, true);
    var css = document.getElementById(CSS_ID);
    if (css) css.remove();
    if (shared.openSettings === openSettings) delete shared.openSettings;
    if (shared.settingsGone === cleanup) delete shared.settingsGone;
  }

  shared.openSettings = openSettings;
  shared.settingsGone = cleanup;
  window.addEventListener("ducky:browser-settings", onOpenEvent);
  document.addEventListener("keydown", onKey, true);
  dropOldSettings();

  var bag = window.__duckyPluginBootCleanups = window.__duckyPluginBootCleanups || {};
  var before = bag.browser;
  bag.browser = function () {
    if (before) before();
    cleanup();
  };
})();
