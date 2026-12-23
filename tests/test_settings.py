"""The Browser's settings window (ui/settings.js): Save writes only what changed, clearing waits for
the person's yes, and what it says about the engine comes from the app. Run on tests/fake_app.py."""

from __future__ import annotations

import re

from fake_app import MAIN, ROOT, ducky

RUNTIME = {"ok": True, "engine": "WebView2", "browser_version": "131.0.1", "chrome_major": 131,
           "protections": ["Pages can't reach Ducky", "Bad certificates are refused"],
           "user_data_dir": r"D:\Ducky\pages", "disk_mb": 42, "newer_engine": False}
NEWER = "A newer browser engine is ready. Close the Browser's pages to use it."


def _ready(app) -> None:
    """Ducky's window is up with every script in it, and a record of the Browser's pages being covered."""
    app.wait_scripts()
    app.page.evaluate("""() => {
      window.__cover = [];
      window.__duckySetBrowserUiCover = (on) => window.__cover.push(on);
    }""")


def _open(app, section: str = "") -> None:
    _ready(app)
    app.page.evaluate("s => window.__duckyBrowserPlugin.openSettings(s)", section)
    app.page.wait_for_selector(".browser-settings-overlay")


def _prefs_saves(app) -> int:
    return app.disk.saves.count("prefs")


def test_save_without_a_change_writes_nothing() -> None:
    with ducky(prefs={"searchEngine": "bing"}, api={"browser_runtime_info": RUNTIME}) as app:
        app.wait_strip(["*UEFNDUCKY"])
        _open(app)
        app.disk.saves.clear()
        app.page.click("#bs-save")
        app.page.wait_for_selector(".browser-settings-overlay", state="detached")
        app.page.wait_for_timeout(200)
        assert _prefs_saves(app) == 0
        assert app.saved("prefs") == {"searchEngine": "bing"}


def test_one_change_writes_that_one_setting() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        _open(app)
        app.page.select_option("#bs-sleep", "4")
        app.page.click("#bs-save")
        app.wait_saved(lambda: app.saved("prefs") == {"sleepAfter": 4}, "the sleep setting")
        assert _prefs_saves(app) == 1


def test_never_unloading_is_kept_as_zero_hours() -> None:
    with ducky(prefs={"sleepAfter": 4}) as app:
        app.wait_strip(["*UEFNDUCKY"])
        _open(app)
        assert app.page.input_value("#bs-sleep") == "4"
        app.page.select_option("#bs-sleep", "0")
        app.page.click("#bs-save")
        app.wait_saved(lambda: app.saved("prefs") == {"sleepAfter": 0}, "never unload")


def test_the_login_sections_changes_are_saved_with_the_rest() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        _ready(app)
        app.page.evaluate("""() => {
          window.__mounts = [];
          window.__duckyBrowserPlugin.loginSections = (mount, say) => {
            mount.innerHTML = '<h3 id="fake-logins">Logins</h3>';
            say("Logins are locked.");
            window.__mounts.push("on");
            return { changes: () => ({ logins: "lock" }), unmount: () => window.__mounts.push("off") };
          };
        }""")
        app.page.evaluate("window.__duckyBrowserPlugin.openSettings()")
        order = app.page.eval_on_selector_all(".browser-settings-body > *", "els => els.map(e => e.dataset.section)")
        assert order == ["general", "logins", "history", "privacy", "site", "security"]
        assert app.page.text_content("#bs-say") == "Logins are locked."
        app.page.fill("#bs-home", "https://start.com")
        app.page.click("#bs-save")
        app.wait_saved(lambda: app.saved("prefs") == {"homepage": "https://start.com", "logins": "lock"})
        assert app.page.evaluate("window.__mounts") == ["on", "off"]


def test_without_login_sections_their_place_is_left_out() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        _ready(app)
        app.page.evaluate("() => { const s = window.__duckyBrowserPlugin; delete s.loginSections; s.openSettings(); }")
        order = app.page.eval_on_selector_all(".browser-settings-body > *", "els => els.map(e => e.dataset.section)")
        assert order == ["general", "history", "privacy", "site", "security"]


def test_the_login_choices_stand_below_each_other() -> None:
    logins = {"ok": True, "account": "me", "others": False, "vault": "none", "why": "", "hello": "", "kept": True}
    with ducky(api={"browser_pane_logins": logins}) as app:
        app.wait_strip(["*UEFNDUCKY"])
        _open(app, "logins")
        app.page.wait_for_selector("#bs-logins [data-part=logins]")
        at = app.page.eval_on_selector_all("#bs-logins input[type=radio]", "els => els.map(e => e.getBoundingClientRect().toJSON())")
        assert len({r["left"] for r in at}) == 1 and len({r["top"] for r in at}) == 3
        assert not app.page.is_visible("text=Also delete the logins kept so far?")  # for "Private" only


def test_an_older_app_shows_no_login_settings() -> None:
    with ducky() as app:  # it has neither browser_pane_logins nor browser_sites_list
        app.wait_strip(["*UEFNDUCKY"])
        _open(app)
        app.page.wait_for_function("document.querySelectorAll('#bs-logins section[data-ready]').length === 2")
        assert app.page.inner_text("#bs-logins") == ""


def test_an_older_app_keeps_the_login_setting_it_still_reads() -> None:
    old = {"keepLogins": True, "enableCdp": False, "homepage": "https://h.com"}
    with ducky(prefs=old) as app:  # an app without browser_pane_logins
        app.wait_strip(["*H"])
        _ready(app)
        app.page.wait_for_function("window.__api.some(c => c[0] === 'browser_pane_logins')")
        app.page.wait_for_timeout(200)
        assert app.saved("prefs") == old


def test_the_old_login_and_debugging_settings_are_removed_once() -> None:
    old = {"keepLogins": True, "enableCdp": False, "homepage": "https://h.com"}
    with ducky(prefs=old, api={"browser_pane_logins": {"ok": True}}) as app:
        app.wait_strip(["*H"])
        _ready(app)
        app.wait_saved(lambda: app.saved("prefs") == {"homepage": "https://h.com"}, "the old settings gone")
        app.disk.saves.clear()
        app.restart()
        app.wait_strip(["*H"])
        _ready(app)
        app.page.wait_for_timeout(300)
        assert _prefs_saves(app) == 0


def test_cancelled_clearing_clears_nothing() -> None:
    old = {"history": {"v": 1, "rows": [{"url": "https://old.com/", "title": "Old", "at": 1}]}}
    api = {"browser_clear_browsing_data": {"ok": False, "error": "cancelled"}, "browser_runtime_info": RUNTIME}
    with ducky(saved=old, api=api) as app:
        app.wait_strip(["*UEFNDUCKY"])
        _open(app, "privacy")
        for button in ("#bs-clear-cookies", "#bs-clear-all"):
            app.page.evaluate("document.querySelector('#bs-status').textContent = ''")
            app.page.click(button)
            app.page.wait_for_function("document.querySelector('#bs-status').textContent === 'Nothing was cleared.'")
        assert app.asked("browser_clear_browsing_data") == [["cookies"], ["all"]]
        assert app.saved("history")["rows"][0]["url"] == "https://old.com/"


def test_clearing_says_what_went() -> None:
    api = {"browser_clear_browsing_data": {"ok": True}, "browser_runtime_info": RUNTIME}
    with ducky(api=api) as app:
        app.wait_strip(["*UEFNDUCKY"])
        _open(app)
        app.page.click("#bs-clear-cache")
        app.page.wait_for_function("document.querySelector('#bs-status').textContent === 'Cache cleared.'")


def test_the_engine_says_only_what_the_app_says() -> None:
    with ducky(api={"browser_runtime_info": RUNTIME | {"newer_engine": True}}) as app:
        app.wait_strip(["*UEFNDUCKY"])
        _open(app)
        app.page.wait_for_function("document.querySelector('#bs-prot').children.length === 2")
        assert app.page.eval_on_selector_all("#bs-prot li", "els => els.map(e => e.textContent)") == RUNTIME["protections"]
        assert app.page.text_content("#bs-profile") == r"Profile: D:\Ducky\pages"
        assert app.page.text_content("#bs-newer") == NEWER
        assert app.page.is_visible("#bs-newer")
        assert "42 MB" in app.page.text_content("#bs-disk")


def test_the_size_is_said_once_the_app_has_counted_it() -> None:
    with ducky(api={"browser_runtime_info": RUNTIME | {"disk_mb": 0}}) as app:  # its first answer
        app.wait_strip(["*UEFNDUCKY"])
        _open(app)
        app.page.wait_for_function("document.querySelector('#bs-prot').children.length === 2")
        assert app.page.text_content("#bs-disk") == ""
        app.page.evaluate("window.__apiAnswers.browser_runtime_info.disk_mb = 42")
        app.page.wait_for_function("document.querySelector('#bs-disk').textContent.includes('about 42 MB')")


def test_no_newer_engine_no_line() -> None:
    with ducky(api={"browser_runtime_info": RUNTIME}) as app:
        app.wait_strip(["*UEFNDUCKY"])
        _open(app)
        app.page.wait_for_function("document.querySelector('#bs-prot').children.length === 2")
        assert not app.page.is_visible("#bs-newer")


def test_nothing_is_said_about_the_engine_before_it_is_known() -> None:
    with ducky() as app:  # an app without browser_runtime_info
        app.wait_strip(["*UEFNDUCKY"])
        _open(app)
        app.page.wait_for_timeout(200)
        assert app.page.text_content("#bs-profile") == ""
        assert app.page.eval_on_selector_all("#bs-prot li", "els => els.length") == 0
        assert not app.page.is_visible("#bs-engine-row")


def test_the_window_opens_on_a_section() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        _open(app, "security")
        assert app.page.eval_on_selector_all(".is-target", "els => els.map(e => e.id)") == ["bs-sec-security"]
        app.page.keyboard.press("Escape")
        app.page.wait_for_selector(".browser-settings-overlay", state="detached")
        app.page.evaluate("window.dispatchEvent(new CustomEvent('ducky:browser-settings', {detail: {section: 'privacy'}}))")
        app.page.wait_for_selector("#bs-sec-privacy.is-target")


def test_the_pages_stay_covered_while_it_is_open() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        _open(app)
        assert app.page.evaluate("window.__cover") == [True]
        app.page.mouse.click(5, 5)  # beside the window
        app.page.wait_for_selector(".browser-settings-overlay", state="detached")
        assert app.page.evaluate("window.__cover") == [True, False]


def test_a_history_row_opens_its_address() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        _ready(app)
        app.page.evaluate("""() => {
          window.__went = [];
          const shared = window.__duckyBrowserPlugin;
          shared.history = { read: async () => [{ url: "https://a.com/", title: "A" }], clear: async () => {} };
          shared.openAddress = (url) => window.__went.push(url);
          shared.openSettings("history");
        }""")
        app.page.click(".browser-settings-hist-row")
        assert app.page.evaluate("window.__went") == ["https://a.com/"]
        assert not app.page.query_selector(".browser-settings-overlay")


def test_no_fixed_folder_or_debugging_switch_anywhere() -> None:
    code = (ROOT / "ui" / "settings.js").read_text(encoding="utf-8")
    assert not re.search(r"webview2_browser|LOCALAPPDATA|UEFN-Ducky\\\\", code, re.I)
    assert not re.search(r"CDP|remote debugging|DevTools", code)
    assert "Host objects" not in code and "WebMessage bridge" not in code
    boot = (ROOT / "ui" / "boot.js").read_text(encoding="utf-8")
    assert "webview2_browser" not in boot and "bs-cdp" not in boot


def test_main_tab_is_untouched_by_the_window() -> None:
    """Opening and closing the settings neither opens nor closes a Browser window."""
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        _open(app)
        app.page.click(".browser-settings-close")
        app.page.wait_for_selector(".browser-settings-overlay", state="detached")
        assert app.disk.tabs["main"] == [MAIN]
