"""Page tabs without a web page (ducky://settings) and an extension's pages, run in Edge inside a
stand-in for Ducky's window. The settings here are the test's own: only the tab is looked at."""

from __future__ import annotations

from contextlib import contextmanager

from fake_app import MAIN, ducky

SETTINGS = """window.__shown = [];
ownPages.settings = {
  title: "Settings",
  show(root, section) { window.__shown.push("show " + section); root.innerHTML = '<p id="mine">' + section + "</p>"; },
  hide() { window.__shown.push("hide"); },
};"""
OPTIONS = "ducky-extension:abcdefghijklmnopabcdefghijklmnop/options"


@contextmanager
def _browser(**start):
    """The Browser with the test's own settings page, its homepage up."""
    with ducky(**start) as app:
        app.context.route("**/ui/settings_page.js*",
                          lambda route: route.fulfill(content_type="text/javascript", body=SETTINGS))
        app.restart()
        app.wait_strip(["*UEFNDUCKY"])
        yield app


def _shown(app) -> list[str]:
    return app.tab().evaluate("window.__shown")


def _own_id(app) -> str:
    return app.tab().evaluate("tabs.find((t) => t.url.startsWith('ducky://')).id")


def _saved_urls(app) -> list[str]:
    return [t["url"] for t in app.saved("windows").get("windows", {}).get(MAIN, {}).get("tabs", [])]


def _no_native_call(app, tab: str) -> None:
    calls = app.page.evaluate("window.__calls")
    assert [c for c in calls if (c["params"] or {}).get("tab") == tab] == []


def test_the_settings_open_in_a_tab_with_no_native_page() -> None:
    with _browser() as app:
        tab = app.tab()
        tab.evaluate("openSettings('logins')")
        app.wait_strip(["UEFNDUCKY", "*Settings"])
        assert tab.inner_text("#own-page #mine") == "logins"
        assert tab.input_value("#url") == "ducky://settings/logins"
        for button in ("#back", "#forward", "#reload", "#sec"):
            assert tab.is_disabled(button), button
        assert not tab.is_visible("#agents") and not tab.is_visible("#shield")
        assert tab.is_hidden("#notice")
        # Past a few rounds of placing the page and one of putting a hidden one back.
        app.page.wait_for_timeout(2500)
        _no_native_call(app, _own_id(app))


def test_it_goes_and_comes_with_its_tab() -> None:
    with _browser() as app:
        tab = app.tab()
        tab.evaluate("openSettings()")
        app.wait_strip(["UEFNDUCKY", "*Settings"])
        own = _own_id(app)
        tab.click(".ptab >> nth=0")
        app.wait_strip(["*UEFNDUCKY", "Settings"])
        assert tab.is_hidden("#own-page") and tab.is_visible("#agents") and tab.is_enabled("#reload")
        tab.click(".ptab >> nth=1")
        app.wait_strip(["UEFNDUCKY", "*Settings"])
        assert _shown(app) == ["show ", "hide", "show "]

        tab.click(".ptab.is-active .ptab-close")
        app.wait_strip(["*UEFNDUCKY"])
        assert _shown(app)[-1] == "hide" and tab.is_hidden("#own-page")
        _no_native_call(app, own)


def test_there_is_one_settings_tab_and_it_goes_to_the_section() -> None:
    with _browser() as app:
        tab = app.tab()
        app.go("ducky://settings/history")
        app.wait_strip(["UEFNDUCKY", "*Settings"])
        assert tab.inner_text("#mine") == "history"
        tab.click(".ptab >> nth=0")
        tab.evaluate("window.postMessage({channel: 'browser-plugin-boot', type: 'open-settings', section: 'logins'}, '*')")
        app.wait_strip(["UEFNDUCKY", "*Settings"])
        assert tab.inner_text("#mine") == "logins"
        # Its own tab on screen already: only the section changes.
        tab.evaluate("openSettings('security')")
        assert tab.inner_text("#mine") == "security"
        assert app.strip() == ["UEFNDUCKY", "*Settings"]


def test_an_unknown_page_says_so() -> None:
    with _browser() as app:
        app.go("ducky://nothing")
        app.tab().wait_for_function("document.getElementById('notice').textContent === 'There is no such page.'")
        assert app.tab().is_hidden("#own-page")


def test_a_web_address_typed_there_opens_in_the_same_tab() -> None:
    with _browser() as app:
        app.tab().evaluate("openSettings()")
        app.wait_strip(["UEFNDUCKY", "*Settings"])
        own = _own_id(app)
        app.go("a.com")
        app.wait_strip(["UEFNDUCKY", "*A"])
        assert app.calls("browser.open")[-1] == {"tab": own, "url": "https://a.com"}
        assert app.calls("browser.navigate") == []
        assert app.tab().is_hidden("#own-page") and _shown(app)[-1] == "hide"


def test_the_settings_are_back_after_a_restart() -> None:
    with _browser() as app:
        app.tab().evaluate("openSettings('logins')")
        app.wait_strip(["UEFNDUCKY", "*Settings"])
        app.wait_saved(lambda: _saved_urls(app)[1:] == ["ducky://settings/logins"], "the settings' tab")
        app.restart()
        app.wait_strip(["UEFNDUCKY", "*Settings"])
        assert app.tab().inner_text("#mine") == "logins"
        assert app.loaded() == []  # the page beside it sleeps, and this one has none
        _no_native_call(app, _own_id(app))


def test_an_extensions_page_opens_in_a_page_of_its_own_and_is_never_saved() -> None:
    with _browser() as app:
        home = app.tab().evaluate("activeTab")
        app.go(OPTIONS)  # typed over a web page: the app keeps the two apart
        app.page.wait_for_function("url => window.__calls.some(c => c.method === 'browser.open' && c.params.url === url)",
                                   arg=OPTIONS)
        assert {"tab": home} in app.calls("browser.close")
        assert app.calls("browser.navigate") == []

        app.tab().evaluate("url => openTab(url)", "https://b.com")
        app.wait_saved(lambda: _saved_urls(app) == ["https://b.com"], "the window without the extension's page")
        app.tab().click(".ptab >> nth=0")
        app.go("a.com")
        app.page.wait_for_function("window.__calls.some(c => c.method === 'browser.open' && c.params.url === 'https://a.com')")
        assert app.calls("browser.close").count({"tab": home}) == 2


def test_a_website_cannot_open_our_pages() -> None:
    with _browser() as app:
        app.push({"type": "browser_pane_new_window", "pane_id": f"{MAIN}::x", "url": "ducky://settings"})
        app.page.wait_for_timeout(300)
        assert app.strip() == ["*UEFNDUCKY"]


def test_the_page_hears_who_it_belongs_to_and_reaches_the_app() -> None:
    with _browser() as app:
        tab = app.tab()
        work = {"id": "abcdef", "name": "Work", "color": "#4488ff"}
        tab.evaluate("window.addEventListener('ducky-profiles', () => { window.__heard = profile.name + ' of ' + profiles.length; })")
        tab.evaluate("d => window.postMessage({channel: 'browser-plugin-boot', type: 'profiles', ...d}, '*')",
                     {"profile": work, "profiles": [{"id": "", "name": "Me", "color": "#222222"}, work]})
        tab.wait_for_function("window.__heard === 'Work of 2'")

        app.page.evaluate("""() => window.addEventListener('message', (e) => {
            if (e.data && e.data.type === 'app') window.__asked = e.data; })""")
        tab.evaluate("() => { askApp('some_method', [1, 'two']).catch(() => {}); }")
        app.page.wait_for_function("window.__asked")
        asked = app.page.evaluate("window.__asked")
        assert (asked["name"], asked["args"], asked["tab"]) == ("some_method", [1, "two"], MAIN)
