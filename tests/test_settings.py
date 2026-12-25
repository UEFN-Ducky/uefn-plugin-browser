"""ducky://settings (ui/settings_page.js): every change counts at once, clearing waits for the person's
yes, and what it says about the engine comes from the app. Run on tests/fake_app.py."""

from __future__ import annotations

import re

import pytest

from fake_app import MAIN, ROOT, ducky, is_on

RUNTIME = {"ok": True, "engine": "WebView2", "browser_version": "131.0.1", "chrome_major": 131,
           "protections": ["Pages can't reach Ducky", "Bad certificates are refused"],
           "user_data_dir": r"D:\Ducky\pages", "disk_mb": 42, "newer_engine": False}
NEW_APP = RUNTIME | {"features": ["profiles", "extensions"]}
NEWER = "A newer browser engine is ready. Close the Browser's pages to use it."
OLD_APP_SECTIONS = ["logins", "agents", "privacy", "search", "history", "about"]
VISITS = {"history": {"v": 1, "rows": [{"url": "https://old.com/", "title": "Old", "at": 1}]}}


def settings(app, section: str = ""):
    """The Browser's page with its settings open on that section, once its pages are there."""
    tab = app.tab()
    tab.wait_for_function("() => restored && !!window.DuckyKit && !!activeTab && tabs.some((t) => t.state && t.state.ready)")
    tab.evaluate("(section) => openSettings(section)", section)
    tab.wait_for_selector("#settings-page")
    drawn(tab)
    return tab


def drawn(tab) -> None:
    """Until the browser has put the frame on screen: a click before that lands on the window behind it."""
    tab.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")


def _shown(tab) -> str:
    return tab.get_attribute("#settings-page nav [aria-current]", "data-section")


def _sections(tab) -> list[str]:
    return tab.eval_on_selector_all("#settings-page nav button", "els => els.filter(e => !e.hidden).map(e => e.dataset.section)")


def _wait_said(tab, words: str) -> None:
    tab.wait_for_function("(words) => document.querySelector('.sp-say').textContent === words", arg=words)


def _picked(tab, field: str) -> str:
    return tab.inner_text(f"{field} button")


def _pick(tab, field: str, words: str) -> None:
    """Choose from one of the kit's lists."""
    tab.click(f"{field} button")
    tab.click(f"{field} [role=option]:text-is('{words}')")


def _cleared(app) -> list[str]:
    return [args[0] for args in app.asked("browser_clear_browsing_data")]


# ── The page ──


def test_each_section_opens_and_becomes_the_tabs_address() -> None:
    with ducky(api={"browser_runtime_info": NEW_APP}) as app:
        tab = settings(app)
        tab.wait_for_function("features.includes('extensions')")
        assert _sections(tab) == ["extensions", *OLD_APP_SECTIONS]
        assert tab.locator("#settings-page nav button > svg:first-child").count() == len(OLD_APP_SECTIONS) + 1
        for section in _sections(tab):
            tab.click(f'#settings-page nav [data-section="{section}"]')
            assert _shown(tab) == section
            assert tab.query_selector(f"#sp-{section}")
            assert tab.evaluate("tabById(activeTab).url") == f"ducky://settings/{section}"
            assert tab.input_value("#url") == f"ducky://settings/{section}"


def test_an_older_app_has_no_extensions() -> None:
    with ducky(api={"browser_runtime_info": RUNTIME}) as app:
        tab = settings(app, "profiles")
        assert _sections(tab) == OLD_APP_SECTIONS
        assert _shown(tab) == "logins"


@pytest.mark.parametrize("name, section", [
    ("general", "search"), ("profiles", "logins"), ("site", "about"), ("security", "about"), ("privacy", "privacy"), ("nothing", "logins")])
def test_the_old_names_still_lead_somewhere(name, section) -> None:
    with ducky(api={"browser_runtime_info": RUNTIME}) as app:
        assert _shown(settings(app, name)) == section


def test_in_a_narrow_panel_the_list_is_a_row_on_top() -> None:
    with ducky(api={"browser_runtime_info": NEW_APP}) as app:
        tab = settings(app, "search")
        where = """() => { const box = (s) => document.querySelector(s).getBoundingClientRect();
          const nav = box('#settings-page nav'), main = box('.sp-main');
          return { beside: nav.right <= main.left, above: nav.bottom <= main.top, fits: main.right <= innerWidth }; }"""
        assert tab.evaluate(where) == {"beside": True, "above": False, "fits": True}
        app.page.evaluate("document.querySelector('iframe').style.width = '420px'")
        tab.wait_for_function("innerWidth === 420")
        assert tab.evaluate(where) == {"beside": False, "above": True, "fits": True}


def test_the_page_opens_no_window_and_closes_none() -> None:
    with ducky() as app:
        tab = settings(app)
        tab.evaluate("closeTab(activeTab)")
        tab.wait_for_selector("#settings-page", state="detached")
        assert app.disk.tabs["main"] == [MAIN]


def test_only_duckys_own_controls_and_colours() -> None:
    for name in ("settings_page.js", "extensions.js", "downloads.js"):
        code = (ROOT / "ui" / name).read_text(encoding="utf-8")
        assert not re.search(r'(type = |el\(|make\()"(checkbox|radio|select)"', code), name
        assert not re.search(r"rgba?\(|#[0-9a-f]{6}\b|#[0-9a-f]{3}[ ;]", code), name


def test_an_app_without_the_kit_says_what_to_do() -> None:
    with ducky() as app:
        app.context.route("**/_kit/ducky.js", lambda route: route.fulfill(status=404, body=""))
        app.restart()
        app.wait_strip(["*UEFNDUCKY"])
        tab = app.tab()
        tab.evaluate("openSettings('search')")
        tab.wait_for_selector("#sp-search >> text=Update UEFN Ducky to change these settings.")


# ── New tab and search ──


def test_looking_writes_nothing() -> None:
    with ducky(prefs={"searchEngine": "bing"}, api={"browser_runtime_info": RUNTIME}) as app:
        tab = settings(app, "search")
        assert _picked(tab, "#sp-engine") == "Bing"
        tab.focus("#sp-home")
        tab.press("#sp-home", "Enter")
        for section in _sections(tab):
            tab.click(f'#settings-page nav [data-section="{section}"]')
        app.page.wait_for_timeout(200)
        assert app.calls("prefs.set") == []
        assert app.saved("prefs") == {"searchEngine": "bing"}


def test_one_change_writes_that_one_setting_at_once() -> None:
    with ducky(prefs={"sleepAfter": 4}) as app:
        tab = settings(app, "search")
        assert _picked(tab, "#sp-sleep") == "4 hours"
        _pick(tab, "#sp-sleep", "Never")
        app.wait_saved(lambda: app.saved("prefs") == {"sleepAfter": 0}, "never unload")
        assert app.calls("prefs.set") == [{"id": "sleepAfter", "value": 0}]


def test_a_text_counts_on_enter_and_when_its_field_is_left() -> None:
    with ducky() as app:
        tab = settings(app, "search")
        assert tab.input_value("#sp-home") == "https://uefnducky.org"
        tab.fill("#sp-home", "https://start.com")
        app.page.wait_for_timeout(100)
        assert app.calls("prefs.set") == []
        tab.press("#sp-home", "Enter")
        app.wait_saved(lambda: app.saved("prefs") == {"homepage": "https://start.com"}, "the homepage")
        tab.fill("#sp-home", "")
        tab.focus("#sp-sleep button")
        app.wait_saved(lambda: app.saved("prefs") == {"homepage": "https://uefnducky.org"}, "the usual homepage")
        assert tab.input_value("#sp-home") == "https://uefnducky.org"
        assert len(app.calls("prefs.set")) == 2


def test_a_text_is_kept_when_the_page_goes_away_under_it() -> None:
    with ducky() as app:
        tab = settings(app, "search")
        tab.fill("#sp-home", "https://start.com")
        tab.evaluate("activateTab(tabs[0].id)")
        app.wait_saved(lambda: app.saved("prefs") == {"homepage": "https://start.com"}, "the homepage")


def test_an_own_search_address_shows_with_its_choice_only() -> None:
    with ducky() as app:
        tab = settings(app, "search")
        assert not tab.is_visible("#sp-custom")
        _pick(tab, "#sp-engine", "Custom URL template")
        tab.wait_for_selector("#sp-custom", state="visible")
        tab.fill("#sp-custom", "https://find.com/")
        tab.press("#sp-custom", "Enter")
        _wait_said(tab, "Put %s where your words go. Until then DuckDuckGo searches.")
        tab.fill("#sp-custom", "https://find.com/?q=%s")
        tab.press("#sp-custom", "Enter")
        app.wait_saved(lambda: app.saved("prefs") == {"searchEngine": "custom", "searchCustom": "https://find.com/?q=%s"})
        tab.wait_for_function("toNavigable('two ducks') === 'https://find.com/?q=two%20ducks'")


# ── Logins, agents and extensions ──


def test_a_change_that_could_not_be_saved_goes_back() -> None:
    with ducky(api={"browser_pane_logins": {"ok": True, "vault": "none", "hello": ""}}) as app:
        tab = settings(app, "search")
        app.page.evaluate("""() => { const no = Promise.reject(new Error('locked')); no.catch(() => {});
            window.__answers['prefs.set'] = no; }""")
        _pick(tab, "#sp-engine", "Custom URL template")
        _wait_said(tab, "This setting couldn't be saved: locked")
        assert _picked(tab, "#sp-engine") == "DuckDuckGo" and not tab.is_visible("#sp-custom")

        tab.click('#settings-page nav [data-section="logins"]')
        switch = '[data-part="logins"] [role="switch"]'
        assert is_on(tab, switch)
        tab.click(switch)
        _wait_said(tab, "This setting couldn't be saved: locked")
        assert is_on(tab, switch)


def test_the_rule_for_agents_is_one_sentence() -> None:
    with ducky(api={"browser_sites_list": {"ok": True, "sites": []}}) as app:
        tab = settings(app, "agents")
        assert tab.inner_text("#sp-agents > .sp-hint") == "Agents only see tabs you turn on or they opened."


def test_the_extensions_come_and_go_with_their_section() -> None:
    with ducky(api={"browser_runtime_info": NEW_APP}) as app:
        tab = app.tab()
        tab.wait_for_function("() => restored && !!activeTab")
        tab.evaluate("""() => {
          window.__mounts = [];
          extensionSettings.mount = (root) => { root.textContent = 'mine'; window.__mounts.push('on'); };
          extensionSettings.unmount = () => window.__mounts.push('off');
        }""")
        settings(app, "extensions")
        tab.wait_for_selector("#sp-extensions")
        assert tab.text_content("#sp-extensions") == "mine"
        tab.click('#settings-page nav [data-section="about"]')
        assert tab.evaluate("window.__mounts") == ["on", "off"]


# ── Privacy ──


def test_cancelled_clearing_clears_nothing() -> None:
    api = {"browser_clear_browsing_data": {"ok": False, "error": "cancelled"}, "browser_runtime_info": RUNTIME}
    with ducky(saved=VISITS, api=api) as app:
        tab = settings(app, "privacy")
        for kind in ("cookies", "all"):
            tab.evaluate("document.querySelector('.sp-say').textContent = ''")
            tab.click(f'[data-clear="{kind}"]')
            _wait_said(tab, "Nothing was cleared.")
        assert _cleared(app) == ["cookies", "all"]
        assert "https://old.com/" in [row["url"] for row in app.saved("history")["rows"]]


def test_clearing_says_what_went() -> None:
    api = {"browser_clear_browsing_data": {"ok": True}, "browser_runtime_info": RUNTIME}
    with ducky(saved=VISITS, api=api) as app:
        tab = settings(app, "privacy")
        tab.click('[data-clear="cache"]')
        _wait_said(tab, "Cache cleared.")
        assert app.saved("history")["rows"]
        tab.click('[data-clear="all"]')
        _wait_said(tab, "All browsing data cleared.")
        assert app.saved("history")["rows"] == []
        assert "xclear" not in [p["tab"] for p in app.calls("browser.open")]  # a page is up already


def test_with_no_page_up_an_empty_one_stands_in_for_clearing() -> None:
    with ducky(api={"browser_clear_browsing_data": {"ok": True}, "browser_runtime_info": RUNTIME}) as app:
        tab = settings(app, "privacy")
        tab.evaluate("closeTab(tabs.find((t) => /^https/.test(t.url)).id)")
        tab.click('[data-clear="cache"]')
        _wait_said(tab, "Cache cleared.")
        assert {"tab": "xclear", "url": "about:blank"} in app.calls("browser.open")
        assert "xclear" in [p["tab"] for p in app.calls("browser.close")]
        assert _cleared(app) == ["cache"]
        assert tab.evaluate("tabs.length") == 1  # it never shows among the tabs


def test_an_app_that_cannot_clear_says_so() -> None:
    with ducky(api={"browser_runtime_info": RUNTIME}) as app:
        tab = settings(app, "privacy")
        tab.click('[data-clear="all"]')
        _wait_said(tab, "This version of Ducky can't clear browsing data.")


def test_the_size_is_said_once_the_app_has_counted_it() -> None:
    with ducky(api={"browser_runtime_info": RUNTIME | {"disk_mb": 0}}) as app:  # its first answer
        tab = settings(app, "privacy")
        app.page.wait_for_timeout(200)
        assert tab.text_content("#sp-disk") == ""
        app.page.evaluate("window.__apiAnswers.browser_runtime_info.disk_mb = 42")
        tab.wait_for_function("document.querySelector('#sp-disk').textContent.includes('about 42 MB')")


def test_a_site_the_blocker_is_off_for_goes_back_on() -> None:
    with ducky(saved={"shield": {"v": 1, "off": ["news.com", "shop.com"]}}) as app:
        tab = settings(app, "privacy")
        part = '[data-part="shield"]'
        assert "Off on news.com" in tab.inner_text(part) and "Off on shop.com" in tab.inner_text(part)
        tab.click(f'{part} .sp-row:has-text("news.com") button')
        app.wait_saved(lambda: app.saved("shield")["off"] == ["shop.com"], "the shorter list")
        tab.wait_for_function("!document.querySelector('[data-part=shield]').textContent.includes('news.com')")
        app.page.wait_for_function("window.__calls.some(c => c.params && c.params.command === 'shield'"
                                   " && c.params.off.join() === 'shop.com')")
        tab.click(f"{part} .sp-row button")
        tab.wait_for_function("document.querySelector('[data-part=shield]').textContent.includes('It is on everywhere.')")


# ── History ──


def test_a_history_row_opens_its_address_in_a_page_tab() -> None:
    with ducky(saved=VISITS) as app:
        tab = settings(app, "history")
        tab.click('.sp-visit:has-text("https://old.com/")')
        tab.wait_for_function("tabById(activeTab).url === 'https://old.com/'")
        assert not tab.query_selector("#settings-page")
        assert "https://old.com/" in app.loaded()


def test_history_is_cleared() -> None:
    with ducky(saved=VISITS) as app:
        tab = settings(app, "history")
        tab.wait_for_selector(".sp-visit")
        tab.click('button:has-text("Clear history")')
        _wait_said(tab, "History cleared.")
        assert "No history yet." in tab.inner_text("#sp-history")
        assert app.saved("history")["rows"] == []


# ── About ──


def test_the_engine_says_only_what_the_app_says() -> None:
    with ducky(api={"browser_runtime_info": RUNTIME | {"newer_engine": True}}) as app:
        tab = settings(app, "about")
        tab.wait_for_selector('[data-part="engine"]', state="visible")
        assert tab.eval_on_selector_all('[data-part="engine"] li', "els => els.map(e => e.textContent)") == RUNTIME["protections"]
        text = tab.inner_text('[data-part="engine"]')
        assert "WebView2" in text and "Chromium 131 · 131.0.1" in text and r"Folder: D:\Ducky\pages" in text
        assert tab.text_content("#sp-newer") == NEWER


def test_no_newer_engine_no_line() -> None:
    with ducky(api={"browser_runtime_info": RUNTIME}) as app:
        tab = settings(app, "about")
        tab.wait_for_selector('[data-part="engine"]', state="visible")
        assert not tab.query_selector("#sp-newer")


def test_nothing_is_said_about_the_engine_before_it_is_known() -> None:
    with ducky() as app:  # an app without browser_runtime_info
        tab = settings(app, "about")
        app.page.wait_for_timeout(200)
        assert not tab.is_visible('[data-part="engine"]')


def test_this_site_is_the_page_that_was_on_screen_last() -> None:
    site = {"headline": "Connection is secure", "certificate": "Valid", "host": "uefnducky.org", "cookie_count": 1,
            "detail": "Your information is private."}
    with ducky(api={"browser_site_security": {"ok": True, "site": site}}) as app:
        tab = settings(app, "about")
        tab.wait_for_selector('[data-fact="status"]')
        text = tab.inner_text('[data-part="site"]')
        for words in ("Connection is secure", "Valid", "uefnducky.org", "1 cookie", "Your information is private."):
            assert words in text
        web = tab.evaluate("tabs.find((t) => /^https/.test(t.url)).id")
        assert app.asked("browser_site_security") == [[f"{MAIN}::{web}"]]


def test_without_a_page_there_is_no_site() -> None:
    with ducky(api={"browser_site_security": {"ok": True, "site": {"headline": "wrong"}}}) as app:
        tab = settings(app)
        tab.evaluate("closeTab(tabs.find((t) => /^https/.test(t.url)).id)")
        tab.click('#settings-page nav [data-section="about"]')
        tab.wait_for_selector('[data-fact="status"]')
        assert "No page is open." in tab.inner_text('[data-part="site"]')
        assert app.asked("browser_site_security") == []


# ── Settings of the past (ui/boot.js takes them away) ──


def test_an_older_app_keeps_the_login_setting_it_still_reads() -> None:
    old = {"keepLogins": True, "enableCdp": False, "homepage": "https://h.com"}
    with ducky(prefs=old) as app:  # an app without browser_pane_logins
        app.wait_strip(["*H"])
        app.wait_scripts()
        app.page.wait_for_function("window.__api.some(c => c[0] === 'browser_pane_logins')")
        app.page.wait_for_timeout(200)
        assert app.saved("prefs") == old


def test_the_old_login_and_debugging_settings_are_removed_once() -> None:
    old = {"keepLogins": True, "enableCdp": False, "homepage": "https://h.com"}
    with ducky(prefs=old, api={"browser_pane_logins": {"ok": True}}) as app:
        app.wait_strip(["*H"])
        app.wait_saved(lambda: app.saved("prefs") == {"homepage": "https://h.com"}, "the old settings gone")
        app.disk.saves.clear()
        app.restart()
        app.wait_strip(["*H"])
        app.wait_scripts()
        app.page.wait_for_timeout(300)
        assert app.disk.saves.count("prefs") == 0


def test_no_fixed_folder_or_debugging_switch_anywhere() -> None:
    code = (ROOT / "ui" / "settings_page.js").read_text(encoding="utf-8")
    assert not re.search(r"webview2_browser|LOCALAPPDATA|UEFN-Ducky\\\\", code, re.I)
    assert not re.search(r"CDP|remote debugging|DevTools", code)
    assert "Host objects" not in code and "WebMessage bridge" not in code
    boot = (ROOT / "ui" / "boot.js").read_text(encoding="utf-8")
    assert "webview2_browser" not in boot and "bs-cdp" not in boot
