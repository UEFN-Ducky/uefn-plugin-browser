"""A stand-in for Ducky's window that keeps a plugin's data by the app's own rules.

Dec 13 2026: the saved tabs passed on a stand-in that kept anything, and in the app nothing was
saved. This one runs the plugin's real ui/boot.js and ui/index.html, and a save the app would refuse
or drop fails the test. The rules, from the app's bridge.ts, shellBoot.tsx and host_cache.rs:

* a page's `prefs.set` takes a boolean, string, number or null; a list or an object is refused
* a boot script's prefs hold a list only until Ducky closes
* `plugin_cache_set` keeps an object; a bare list is kept as {} and still answers ok
* while the account's data is locked (its key comes from the site after a start) a read answers ok
  and {}, exactly as if nothing was ever saved, and a save is refused
* each account has its own rows
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://ducky.test"
MAIN = "plugin:browser:browser"  # the Browser's first editor tab; more windows are MAIN~<id>
HOME = "https://uefnducky.org"
LOCKED = "Waiting for this account's data key. Plugin data opens once you're online."

WINDOW = r"""<!doctype html><meta charset="utf-8"><body>
<button class="plugin-header-btn" aria-label="Web Browser">globe</button>
<div id="strip"></div>
<script>
"use strict";
const { wid, tabs, prefs, account, holes, bootAfter, slow, boots, api, answers, open } = START;
window.__calls = [];      // what the Browser's pages asked for since this start
window.__api = [];        // app methods the plugin's scripts called, [name, ...arguments]
window.__apiAnswers = api;   // what window.pywebview.api.<name>() answers, by name
window.__answers = answers;  // what a page's call gets instead of the usual, by method
window.__opened = [];     // editor tabs opened
window.__activated = [];  // editor tabs brought to the front
window.__pushed = [];     // events of the app's push bus
window.__state = null;    // what browser.state answers, when a test sets it
const panes = new Map();  // native pages: gone when Ducky closes, kept when only a page reloads
for (const p of open) panes.set(p.pane_id, { type: "browser_pane_state", title: "", loading: false, ready: true, visible: false, can_back: false,
  hidden_why: "hidden", ...p });
const bag = { ...prefs };
localStorage.setItem("uefn-plugin-ui-prefs:account", account);

const plain = (v) => ["boolean", "string", "number"].includes(typeof v);
function savePrefs() {
  __disk("set", "prefs", Object.fromEntries(Object.entries(bag).filter(([, v]) => plain(v))));
  window.dispatchEvent(new CustomEvent("uefn-plugin-prefs", { detail: { pluginId: "browser" } }));
}

window.__duckyPluginHost = { forPlugin: () => ({ prefs: {
  get: () => ({ ...bag }),
  set(patch) {
    Object.assign(bag, patch);
    for (const [id, v] of Object.entries(patch)) if (v !== null && !plain(v)) __disk("refused", "boot script prefs: " + id);
    savePrefs();
  },
} }) };
const later = () => new Promise((done) => setTimeout(done, slow));
const usual = {
  get_listener_status: async () => ({ ok: true }),
  plugin_cache_get: async (plugin, key) => { await later(); return __disk("get", key); },
  plugin_cache_set: async (plugin, key, data) => { await later(); return __disk("set", key, data); },
  browser_pane_list: async () => ({ ok: true, panes: [...panes.values()] }),
};
// As in the real app: a function for every name, and one it doesn't have is refused when called.
window.pywebview = { api: new Proxy(usual, { get: (own, name) => name in own && !(name in window.__apiAnswers) ? own[name] : async (...args) => {
  // The logins saved for duckies share a method with the person's own: listed here by a name of theirs.
  if (name === "browser_pane_logins" && String(args[0]).startsWith("account")) {
    window.__api.push(["ducky_logins", ...args]);
    return window.__apiAnswers.ducky_logins || { ok: false, error: "unknown action: '" + args[0] + "'" };
  }
  // So does the question who is signed in to Google, which every page asks at its start.
  if (name === "browser_pane_logins" && args[0] === "google") {
    window.__api.push(["google_account"]);
    return window.__apiAnswers.google_account || { ok: false, error: "unknown action: 'google'" };
  }
  window.__api.push([name, ...args]);
  if (!(name in window.__apiAnswers)) throw new Error("method not allowed");
  return window.__apiAnswers[name];
} }) };

const frames = () => [...document.querySelectorAll("iframe")];
window.__uefnPanelPush = (ev) => {
  window.__pushed.push(ev);
  if (ev.type === "duckyos_account_changed") localStorage.setItem("uefn-plugin-ui-prefs:account", ev.account);
  if (!/^browser_(pane_state|pane_new_window|pane_close_window|pane_download|tab_command)$/.test(ev.type)) return;
  for (const f of frames()) {
    if (ev.pane_id === f.dataset.tab || ev.pane_id.startsWith(f.dataset.tab + "::")) {
      f.contentWindow.postMessage({ channel: "uefn-plugin-ui", event: ev }, "*");
    }
  }
};

/** A native page goes to `url`: the events the launcher sends for one page load. The page before it
 *  says nothing more. */
const going = new Map();
function load(pane, url) {
  const title = new URL(url).hostname.replace(/^www\./, "").split(".")[0].toUpperCase();
  const steps = [{ ready: true }, { loading: true, blocked: 0 }, { url }, { can_back: !!pane.url }, { title }, { loading: false }];
  going.set(pane, steps);
  steps.forEach((step, i) => setTimeout(() => {
    if (panes.get(pane.pane_id) === pane && going.get(pane) === steps) window.__uefnPanelPush({ ...Object.assign(pane, step) });
  }, 5 * i));
}

function answer(tab, method, p) {
  const id = tab + "::" + p.tab;
  const pane = panes.get(id);
  if (method in window.__answers) return window.__answers[method];
  switch (method) {
    case "prefs.get": return p.id ? { id: p.id, value: bag[p.id] ?? null } : { prefs: { ...bag } };
    case "prefs.set":
      if (p.value != null && !plain(p.value)) {
        __disk("refused", "prefs.set " + p.id);
        throw new Error("prefs.set value must be boolean | string | number | null");
      }
      if (p.value == null) delete bag[p.id];
      else bag[p.id] = p.value;
      savePrefs();
      return { ok: true };
    case "cache.get": return __disk("get", p.key);
    case "cache.set": return __disk("set", p.key, p.data);
    case "browser.tabs": return { ok: true, tab, panes: [...panes.values()].filter((x) => x.pane_id.startsWith(tab + "::")) };
    case "browser.open":
      if (!pane) {
        const made = { type: "browser_pane_state", pane_id: id, url: "", title: "", loading: false, ready: false, visible: true, can_back: false };
        panes.set(id, made);
        if (p.url) load(made, p.url);
        return { ok: true, ...made };
      }
      return { ok: true, ...pane };
    case "browser.navigate": load(pane, p.url); return { ok: true };
    case "browser.close": panes.delete(id); return { ok: true, closed: !!pane };
    case "browser.bounds":
      if (pane) pane.visible = p.visible;
      return holes ? { ok: true, holes: true } : { ok: true };
    case "browser.state": return window.__state || { ok: true, visible: true, hidden_why: "" };
    default: return { ok: true };
  }
}
window.addEventListener("message", async (e) => {
  const frame = frames().find((f) => f.contentWindow === e.source);
  const msg = e.data;
  if (!frame || !msg || msg.channel !== "uefn-plugin-ui" || !msg.method) return;
  window.__calls.push({ tab: frame.dataset.tab, method: msg.method, params: msg.params });
  let reply;
  try {
    reply = { ok: true, result: await answer(frame.dataset.tab, msg.method, msg.params || {}) };
  } catch (err) {
    reply = { ok: false, error: err.message };
  }
  frame.contentWindow?.postMessage({ channel: msg.channel, id: msg.id, ...reply }, "*");
});

const strip = document.getElementById("strip");
const remember = () => __disk("tabs", wid, [...strip.children].map((t) => t.dataset.tabId));
function openTab(id) {
  if ([...strip.children].some((t) => t.dataset.tabId === id)) return;
  const tab = document.createElement("div");
  tab.dataset.tabId = id;
  tab.innerHTML = '<span>Browser</span><button class="editor-tab-close-btn">x</button>';
  tab.onclick = () => window.__activated.push(id);
  const frame = document.createElement("iframe");
  frame.dataset.tab = id;
  frame.setAttribute("sandbox", "allow-scripts allow-pointer-lock");
  frame.style.cssText = "width:900px;height:520px;border:0";
  frame.src = "/plugin-ui/browser/ui/index.html?t=1";
  tab.querySelector("button").onclick = (e) => {
    e.stopPropagation();
    for (const key of [...panes.keys()]) if (key.startsWith(id + "::")) panes.delete(key);
    tab.remove();
    frame.remove();
    remember();
  };
  strip.append(tab);
  document.body.append(frame);
  remember();
}
window.__duckyOpenPluginUiTab = (plugin, panel, title, opts) => {
  const id = `plugin:${plugin}:${panel}` + (opts && opts.instance ? "~" + opts.instance : "");
  window.__opened.push(id);
  openTab(id);
};
tabs.forEach(openTab);
setTimeout(() => {
  for (const entry of boots) {
    const boot = document.createElement("script");
    boot.src = "/plugin-ui/browser/" + entry;
    document.head.append(boot);
  }
}, bootAfter);
</script></body>"""


# The app's UI kit (/plugin-ui/_kit/ducky.js), as far as the Browser uses it: the same calls, the same
# roles, onChange only when the person changes something.
KIT = r""""use strict";
// The app's colours come with it: a line without one isn't drawn.
document.documentElement.style.setProperty("--border", "#333");
window.DuckyKit = (() => {
  const el = (tag, role, text) => {
    const e = document.createElement(tag);
    if (tag === "button") e.type = "button";
    if (role) e.setAttribute("role", role);
    e.textContent = text || "";
    return e;
  };
  function toggle(o) {
    let v = !!o.value;
    const e = el("button", "switch", o.label);
    const set = (now, fire) => { v = !!now; e.setAttribute("aria-checked", String(v)); if (fire && o.onChange) o.onChange(v); };
    e.addEventListener("click", () => set(!v, true));
    set(v);
    return { el: e, get value() { return v; }, set: (now) => set(now) };
  }
  function choices(o) {
    let v = o.value;
    const e = el("div", "radiogroup");
    const rows = o.options.map((x) => {
      const b = el("button", "radio", x.label);
      b.addEventListener("click", () => set(x.value, true));
      e.append(b);
      return [x.value, b];
    });
    const set = (now, fire) => {
      v = now;
      for (const [value, b] of rows) b.setAttribute("aria-checked", String(value === v));
      if (fire && o.onChange) o.onChange(v);
    };
    set(v);
    return { el: e, get value() { return v; }, set: (now) => set(now) };
  }
  function dropdown(o) {
    let v = o.value;
    const e = el("div");
    const b = el("button");
    const list = el("ul", "listbox");
    list.hidden = true;
    b.setAttribute("aria-label", o.label || "");
    b.addEventListener("click", () => { list.hidden = !list.hidden; });
    for (const x of o.options) {
      const row = el("li", "option", x.label);
      row.addEventListener("mousedown", () => set(x.value, true));
      list.append(row);
    }
    const set = (now, fire) => {
      v = now;
      b.textContent = (o.options.find((x) => x.value === v) || {}).label || "Choose";
      list.hidden = true;
      if (fire && o.onChange) o.onChange(v);
    };
    set(v);
    e.append(b, list);
    return { el: e, get value() { return v; }, set: (now) => set(now) };
  }
  return { toggle, choices, dropdown };
})();
"""


class Disk:
    """What stays when Ducky closes: each account's rows and the editor tabs of each window."""

    def __init__(self, account: str, prefs: dict, saved: dict, tabs: list[str]) -> None:
        self.account = account
        self.locked = False
        self.blinks = 0  # this many reads of the windows still find the data locked
        self.refuse = ""  # every save is refused with this
        self.rows = {account: {"prefs": json.dumps(prefs)} | {k: json.dumps(v) for k, v in saved.items()}}
        self.tabs = {"main": tabs}
        self.saves: list[str] = []
        self.refused: list[str] = []

    def call(self, op: str, key: str, value=None):
        rows = self.rows.setdefault(self.account, {})
        if op == "tabs":
            self.tabs[key] = value
        elif op == "refused":
            self.refused.append(key)
        elif op == "get":
            blink = key == "windows" and self.blinks > 0
            self.blinks -= blink
            return {"ok": True, "data": {} if self.locked or blink else json.loads(rows.get(key, "{}"))}
        elif self.locked or self.refuse:
            return {"ok": False, "error": self.refuse or LOCKED}
        else:
            rows[key] = json.dumps(value if isinstance(value, dict) else {})
            self.saves.append(key)
            return {"ok": True}
        return None


class App:
    """One Ducky window; :meth:`another` opens a second one on the same data."""

    def __init__(self, context, disk: Disk, wid: str = "main", **start) -> None:
        self.context, self.disk, self.wid, self.start = context, disk, wid, start
        self.page = context.new_page()
        # A window of its own names the tab it was made for in its address, as in the app.
        focus = f"&focus={quote(start['focus'], safe='')}" if start.get("focus") else ""
        self.page.goto(f"{ORIGIN}/?wid={wid}{focus}")

    def restart(self) -> None:
        self.page.reload()

    def wait_scripts(self) -> None:
        """Until the plugin's start script (ui/boot.js) is in."""
        self.page.wait_for_function("() => { const s = window.__duckyBrowserPlugin;"
                                    " return !!(s && s.history && s.openSettings); }")

    def another(self, *tabs: str, **start) -> App:
        """``focus=<tab>`` makes it a window of its own."""
        self.disk.tabs["second"] = list(tabs)
        return App(self.context, self.disk, "second", **self.start | start)

    def tab(self, tab: str = MAIN):
        """The Browser page inside that editor tab, once it is there: a new frame starts blank."""
        frame = self.page.wait_for_selector(f'iframe[data-tab="{tab}"]', state="attached").content_frame()
        frame.wait_for_url("**/browser/ui/index.html*", wait_until="commit")
        return frame

    def strip(self, tab: str = MAIN) -> list[str]:
        """Its page tabs by title, the one shown marked with a star."""
        return self.tab(tab).eval_on_selector_all(".ptab", "els => els.map(e => "
                                                  "(e.classList.contains('is-active') ? '*' : '') + e.textContent.slice(0, -1))")

    def wait_strip(self, want: list[str], tab: str = MAIN) -> None:
        for _ in range(160):
            if self.strip(tab) == want:
                return self._drawn(tab)
            self.page.wait_for_timeout(50)
        raise AssertionError(f"expected the page tabs {want}, got {self.strip(tab)}")

    def _drawn(self, tab: str) -> None:
        """Until it was drawn once: before that Edge drops a press, on a busy PC one start in ten."""
        for _ in range(100):
            if self.tab(tab).evaluate("performance.getEntriesByName('first-contentful-paint').length"):
                return
            self.page.wait_for_timeout(20)

    def go(self, url: str, tab: str = MAIN) -> None:
        """The person types an address in the page tab on screen."""
        self.tab(tab).fill("#url", url)
        self.tab(tab).press("#url", "Enter")

    def calls(self, method: str, tab: str = "") -> list[dict]:
        return [c["params"] for c in self.page.evaluate("window.__calls")
                if c["method"] == method and tab in ("", c["tab"])]

    def loaded(self, tab: str = "") -> list[str]:
        """Addresses native pages were opened on since the start."""
        return [p["url"] for p in self.calls("browser.open", tab) if p.get("url")]

    def asked(self, name: str) -> list[list]:
        """The arguments of each call the plugin's scripts made to the app method *name*."""
        return [c[1:] for c in self.page.evaluate("window.__api") if c[0] == name]

    def push(self, event: dict) -> None:
        self.page.evaluate("ev => window.__uefnPanelPush(ev)", event)

    def saved(self, key: str) -> dict:
        return json.loads(self.disk.rows.get(self.disk.account, {}).get(key, "{}"))

    def wait_saved(self, ready, what: str = "the save"):
        """Until `ready()` is true: a save waits a moment for more changes."""
        for _ in range(120):
            if ready():
                return
            self.page.wait_for_timeout(50)
        raise AssertionError(f"{what} never came; saved: {self.disk.rows}")


def is_on(tab, selector: str) -> bool:
    """A switch or a choice of the UI kit: they are buttons, no checkboxes."""
    return tab.get_attribute(selector, "aria-checked") == "true"


def _serve(route, disk: Disk, start: dict) -> None:
    where = urlsplit(route.request.url)
    if where.path == "/":
        wid = parse_qs(where.query)["wid"][0]
        prefs = json.loads(disk.rows.get(disk.account, {}).get("prefs", "{}"))
        boots = json.loads((ROOT / "plugin.json").read_text("utf-8"))["contributes"]["shell.boot"] if start.get("helper", True) else []
        begin = {"wid": wid, "tabs": disk.tabs.get(wid, []), "prefs": prefs, "account": disk.account,
                 "holes": start.get("holes", True), "bootAfter": start.get("boot_after", 0), "slow": start.get("slow", 5),
                 "boots": [boot["entry"] for boot in boots], "open": start.get("open", []),
                 "api": start.get("api", {}), "answers": start.get("answers", {})}
        route.fulfill(content_type="text/html", body=WINDOW.replace("START", json.dumps(begin), 1))
    elif where.path == "/plugin-ui/_kit/ducky.js":
        route.fulfill(content_type="text/javascript", body=KIT)
    elif where.path.startswith("/plugin-ui/browser/"):
        route.fulfill(path=ROOT / where.path.removeprefix("/plugin-ui/browser/"))
    else:
        route.fulfill(status=404, body="")


@contextmanager
def ducky(account: str = "me", prefs: dict | None = None, saved: dict | None = None, tabs=(MAIN,),
          locked: bool = False, refusals: bool = False, **start):
    """A running Ducky with these editor tabs open. ``refusals``: the test makes saves fail itself.
    ``api={name: answer}``: app methods its scripts may call (:meth:`App.asked` lists the calls);
    ``answers={method: answer}``: the same for the Browser pages' own calls (``browser.logins``).
    ``open=[{pane_id, url, …}]``: native pages that are up already, as after a move from another
    window. ``helper=False``: an app that runs no start script in this window.
    Both answers can change while it runs: ``page.evaluate("window.__apiAnswers.<name> = ...")``."""
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="msedge")
        except Exception as exc:  # no Edge / browser on this machine
            pytest.skip(f"no browser: {exc}")
        context = browser.new_context()
        disk = Disk(account, prefs or {}, saved or {}, list(tabs))
        disk.locked = locked
        context.expose_function("__disk", disk.call)
        context.route(f"{ORIGIN}/**", lambda route: _serve(route, disk, start))
        yield App(context, disk, **start)
        browser.close()
        assert refusals or not disk.refused, f"the app keeps none of these: {sorted(set(disk.refused))}"
