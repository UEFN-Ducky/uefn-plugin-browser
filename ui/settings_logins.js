/**
 * Browser settings: how website logins are kept (kept, locked with Windows Hello, or private), the
 * logins saved for the person's duckies, and which sites agents may use. The settings window mounts both with shared.loginSections.
 */
(function () {
  "use strict";

  var shared = window.__duckyBrowserPlugin = window.__duckyBrowserPlugin || {};
  var PLUGIN_ID = "browser";
  var DAY_MS = 864e5;
  var mounted = [];
  var made = 0;

  var CHOICES = [
    { value: "keep", label: "Keep my logins (recommended)" },
    { value: "lock", label: "Keep them, and lock them with Windows Hello while Ducky is closed" },
    { value: "private", label: "Private: forget them when the Browser closes" },
  ];

  /** The app method, or null without an app. A name the app doesn't know is a function here too:
   *  only its answer tells (`missing`). */
  function appMethod(name) {
    var a = window.pywebview && window.pywebview.api;
    if (!a || typeof a[name] !== "function") return null;
    return function () {
      var args = arguments;
      // A refusal or a missing answer comes back as {ok:false}, so callers handle one shape.
      return Promise.resolve()
        .then(function () { return a[name].apply(a, args); })
        .then(function (res) { return res || { ok: false, error: "Ducky didn't answer" }; },
          function (err) { return { ok: false, error: (err && err.message) || String(err) }; });
    };
  }

  /** The app doesn't have the method (an older one, Mac, Linux). */
  function missing(res) {
    return res.ok === false && /method not allowed/i.test(String(res.error));
  }

  function prefs() {
    var host = window.__duckyPluginHost && window.__duckyPluginHost.forPlugin
      ? window.__duckyPluginHost.forPlugin(PLUGIN_ID)
      : null;
    return (host && host.prefs && host.prefs.get()) || {};
  }

  function savedLogins(p) {
    return p.logins === "lock" || p.logins === "private" ? p.logins : "keep";
  }

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text) e.textContent = text;
    return e;
  }

  function section(title, part) {
    var s = el("section", "browser-settings-section");
    s.dataset.part = part;
    s.hidden = true; // until the app answers: an older one doesn't have it
    s.appendChild(el("h3", "", title));
    return s;
  }

  function check(cls, label) {
    var row = el("label", cls);
    var box = document.createElement("input");
    box.type = "checkbox";
    row.appendChild(box);
    row.appendChild(document.createTextNode(" " + label));
    return { row: row, box: box };
  }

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

  function loginsPart(ask, say) {
    var p = prefs();
    var saved = savedLogins(p);
    var keepSaved = p.keepSession !== false;
    var chosen = saved;
    var st = {};
    var busy = false;
    var forgot = false;
    var name = "browser-logins-" + (++made);
    var part = section("Logins", "logins");
    var radios = {};
    var lockWhy = el("p", "browser-settings-hint");
    var line = el("p", "browser-settings-hint browser-logins-now");
    var extra = el("p", "browser-settings-hint");
    var lockNow = el("button", "browser-settings-btn", "Lock now");
    var again = el("button", "browser-settings-btn", "Set up the lock again");
    var forget = check("browser-settings-check", "Also delete the logins kept so far?");
    var session = check("browser-settings-check", "Stay signed in on sites that forget me");
    var sessionRow = el("div", "");
    lockNow.type = again.type = "button";
    session.box.checked = keepSaved;
    sessionRow.appendChild(session.row);
    sessionRow.appendChild(el("p", "browser-settings-hint", "Not for banks and account pages."));

    CHOICES.forEach(function (c) {
      var row = el("label", "browser-settings-check");
      var input = document.createElement("input");
      input.type = "radio";
      input.name = name;
      input.value = c.value;
      input.checked = c.value === saved;
      input.addEventListener("change", function () { if (input.checked) pick(c.value); });
      row.appendChild(input);
      row.appendChild(document.createTextNode(" " + c.label));
      radios[c.value] = input;
      part.appendChild(row);
      if (c.value === "lock") part.appendChild(lockWhy);
    });
    [line, extra, lockNow, again, forget.row, sessionRow].forEach(function (e) { part.appendChild(e); });
    part.appendChild(el("p", "browser-settings-hint",
      "While the Browser is open, a program running as you could read this data. " +
      "A change counts for pages you open from now on."));

    function paint() {
      var hello = typeof st.hello === "string" ? st.hello : "";
      radios.keep.disabled = radios.private.disabled = busy;
      radios.lock.disabled = busy || !!hello;
      radios.lock.parentNode.style.opacity = hello ? "0.55" : "";
      if (hello) lockWhy.textContent = hello;
      lockWhy.hidden = !lockWhy.textContent;
      line.textContent = part.dataset.ready ? nowLine(saved, st) : "";
      extra.textContent = extraLine(st);
      extra.hidden = !extra.textContent;
      lockNow.hidden = !(saved === "lock" && st.vault === "open");
      again.hidden = !wouldNotLock(saved, st);
      forget.row.hidden = chosen !== "private";
      sessionRow.hidden = chosen === "private";
    }

    function settle(value) {
      chosen = value;
      radios[value].checked = true;
      paint();
    }

    // The lock counts only once Windows Hello made its key; otherwise the old choice comes back.
    function pick(value) {
      lockWhy.textContent = "";
      if (value !== "lock" || st.vault === "open" || st.vault === "locked") return settle(value);
      var before = chosen;
      busy = true;
      paint();
      ask("setup").then(function (res) {
        busy = false;
        if (res.ok) return settle("lock");
        lockWhy.textContent = refusedWords(res);
        settle(before);
        say(lockWhy.textContent);
      });
    }

    function refresh() {
      return ask("state").then(function (res) {
        st = res;
        part.dataset.ready = "1";
        part.hidden = missing(res);
        paint();
      });
    }

    lockNow.addEventListener("click", function () {
      lockNow.disabled = true;
      ask("lock").then(function (res) {
        lockNow.disabled = false;
        if (!res.ok) say("The logins couldn't be locked: " + (res.error || "no answer"));
        return refresh();
      });
    });

    again.addEventListener("click", function () {
      again.disabled = true;
      ask("setup").then(function (res) {
        again.disabled = false;
        if (!res.ok) say(refusedWords(res));
        return refresh();
      });
    });

    paint();
    refresh();
    return {
      el: part,
      // Called on Save: deleting the kept logins happens then, once.
      changes: function () {
        var out = {};
        if (chosen !== saved) out.logins = chosen;
        if (session.box.checked !== keepSaved) out.keepSession = session.box.checked;
        if (chosen === "private" && forget.box.checked && !forgot) {
          forgot = true;
          ask("forget").then(function (res) {
            if (!res.ok) say("The kept logins couldn't be deleted: " + (res.error || "no answer"));
          });
        }
        return out;
      },
    };
  }

  /** Seconds or milliseconds since 1970, or a date string; 0 when there is none. */
  function ms(v) {
    if (typeof v === "string") v = isNaN(Number(v)) ? Date.parse(v) : Number(v);
    if (typeof v !== "number" || !isFinite(v) || v <= 0) return 0;
    return v < 1e12 ? v * 1000 : v;
  }

  function dayWords(t) {
    return new Date(t).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  }

  function dayStart(t) {
    var d = new Date(t);
    d.setHours(0, 0, 0, 0);
    return d.getTime();
  }

  function whenWords(t) {
    var d = new Date(t);
    var time = ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2);
    var days = Math.round((dayStart(t) - dayStart(Date.now())) / DAY_MS);
    return time + " " + (days === 0 ? "today" : days === 1 ? "tomorrow" : dayWords(t));
  }

  function sitesPart(list, remove, say) {
    var part = section("Agents may use", "sites");
    var rows = el("div", "browser-settings-sites");
    part.appendChild(rows);
    part.appendChild(el("p", "browser-settings-hint", "Never: banks, payment and account pages."));

    function siteRow(text, host) {
      var row = el("div", "browser-settings-field browser-settings-site");
      var btn = el("button", "browser-settings-btn", "Remove");
      btn.type = "button";
      row.appendChild(el("span", "", text));
      row.appendChild(btn);
      btn.addEventListener("click", function () {
        btn.disabled = true;
        remove(host).then(function (res) {
          if (res.ok !== false) return refresh();
          btn.disabled = false;
          say("That site couldn't be removed: " + (res.error || "no answer"));
        });
      });
      return row;
    }

    function draw(res) {
      part.hidden = missing(res);
      rows.textContent = "";
      if (res.ok === false) {
        rows.appendChild(el("p", "browser-settings-hint", "Ducky can't list the sites right now: " + (res.error || "no answer")));
      } else {
        var until = ms(res.all_until);
        if (until > Date.now()) rows.appendChild(siteRow("Every site, until " + whenWords(until), "*"));
        (res.sites || []).forEach(function (s) {
          var at = ms(s.at);
          rows.appendChild(siteRow(s.host + (at ? ", allowed " + dayWords(at) : ""), s.host));
        });
        if (!rows.childNodes.length) {
          rows.appendChild(el("p", "browser-settings-hint", "No sites yet. An agent asks you in the chat first."));
        }
      }
      part.dataset.ready = "1";
    }

    function refresh() {
      return list().then(draw);
    }

    refresh();
    return { el: part, changes: function () { return {}; } };
  }

  /** Where sites people post on have their login page. */
  var LOGIN_PAGES = {
    "x.com": "https://x.com/i/flow/login",
    "twitter.com": "https://x.com/i/flow/login",
    "linkedin.com": "https://www.linkedin.com/login",
    "reddit.com": "https://www.reddit.com/login/",
    "instagram.com": "https://www.instagram.com/accounts/login/",
    "facebook.com": "https://www.facebook.com/login",
    "discord.com": "https://discord.com/login",
  };

  /** The address of the login page for what the person typed, or "" when they have to give it. */
  function loginPage(typed) {
    var text = typed.trim();
    var bare = text.replace(/^https?:\/\//i, "").replace(/^www\./i, "").replace(/\/+$/, "").toLowerCase();
    if (Object.prototype.hasOwnProperty.call(LOGIN_PAGES, bare)) return LOGIN_PAGES[bare];
    return bare.indexOf("/") > 0 ? text : "";
  }

  /** Logins agents can use and never see. The name and the password are typed into a box of
   *  Windows' own that Ducky's window opens: neither ever reaches this page. */
  function duckyLoginsPart(ask, say) {
    var part = section("Logins for your duckies", "ducky-logins");
    var rows = el("div", "browser-settings-sites");
    var form = el("div", "browser-settings-field");
    var site = document.createElement("input");
    var add = el("button", "browser-settings-btn", "Add a login");
    site.type = "text";
    site.placeholder = "x.com, or the address of a site's login page";
    site.setAttribute("aria-label", "Site to save a login for");
    add.type = "button";
    part.appendChild(el("p", "browser-settings-hint",
      "A ducky you ask can sign in with these, in a window of its own. It never sees the password: " +
      "Windows asks you for it, and Ducky types it on that site only."));
    part.appendChild(rows);
    form.appendChild(site);
    form.appendChild(add);
    part.appendChild(form);
    part.appendChild(el("p", "browser-settings-hint",
      "Kept encrypted on this PC for your Windows user. Best an account made for your duckies, not your own."));

    function loginRow(text, id) {
      var row = el("div", "browser-settings-field browser-settings-site");
      var btn = el("button", "browser-settings-btn", "Remove");
      btn.type = "button";
      row.appendChild(el("span", "", text));
      row.appendChild(btn);
      btn.addEventListener("click", function () {
        btn.disabled = true;
        ask("account_remove", id).then(function (res) {
          if (res.ok) return refresh();
          btn.disabled = false;
          if (res.error !== "cancelled") say("That login couldn't be removed: " + (res.error || "no answer"));
        });
      });
      return row;
    }

    function draw(res) {
      part.hidden = missing(res) || /unknown action/i.test(String(res.error)); // an app without them
      rows.textContent = "";
      if (part.hidden) {
        part.dataset.ready = "1";
        return;
      }
      if (res.ok === false) {
        rows.appendChild(el("p", "browser-settings-hint", res.error || "Ducky can't list the logins right now."));
        rows.appendChild(loginRow("Every saved login", "*"));
      } else {
        (res.accounts || []).forEach(function (a) { rows.appendChild(loginRow(a.site + ", " + a.user, a.id)); });
        if (!rows.childNodes.length) rows.appendChild(el("p", "browser-settings-hint", "None yet."));
      }
      part.dataset.ready = "1";
    }

    function refresh() {
      return ask("accounts").then(draw);
    }

    function save() {
      var page = loginPage(site.value);
      if (!page) return say("Paste the address of that site's login page, starting with https://.");
      say("");
      add.disabled = true;
      ask("account_add", page).then(function (res) {
        add.disabled = false;
        if (!res.ok) return res.error === "cancelled" ? undefined : say(res.error || "The login wasn't saved.");
        site.value = "";
        say("Saved. Your duckies can sign in there now.");
        return refresh();
      });
    }

    add.addEventListener("click", save);
    site.addEventListener("keydown", function (e) { if (e.key === "Enter") save(); });
    refresh();
    return { el: part, changes: function () { return {}; } };
  }

  function loginSections(mount, say) {
    var tell = typeof say === "function" ? say : function () {};
    var logins = appMethod("browser_pane_logins");
    var list = appMethod("browser_sites_list");
    var remove = appMethod("browser_site_remove");
    var parts = [];
    if (logins) parts.push(loginsPart(logins, tell), duckyLoginsPart(logins, tell));
    if (list && remove) parts.push(sitesPart(list, remove, tell));
    parts.forEach(function (p) { mount.appendChild(p.el); });
    var view = {
      changes: function () {
        return parts.reduce(function (out, p) { return Object.assign(out, p.changes()); }, {});
      },
      unmount: function () {
        parts.forEach(function (p) { if (p.el.parentNode) p.el.parentNode.removeChild(p.el); });
        parts = [];
        mounted = mounted.filter(function (v) { return v !== view; });
      },
    };
    mounted.push(view);
    return view;
  }

  shared.loginSections = loginSections;

  function cleanup() {
    mounted.slice().forEach(function (v) { v.unmount(); });
    if (shared.loginSections === loginSections) delete shared.loginSections;
  }

  var bag = window.__duckyPluginBootCleanups = window.__duckyPluginBootCleanups || {};
  var before = bag.browser;
  bag.browser = function () { if (before) before(); cleanup(); };
})();
