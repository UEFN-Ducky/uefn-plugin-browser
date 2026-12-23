"""The Browser page puts back a page the app hid by mistake, run in Edge inside a stand-in for
Ducky's window.

Dec 10 2026: another plugin panel showing (a title-bar plugin menu too) hid the Browser tab's
page, and the app pinned it again only a minute later."""

from __future__ import annotations

from fake_app import ducky

# A heal: the tab asked for again with no address (a first open always has one).
HEALS = "window.__calls.filter(c => c.method === 'browser.open' && c.params.url === '').length"
ASKED = "window.__calls.filter(c => c.method === 'browser.state').length"


def _says(app, **state) -> None:
    """What the app says of the page on screen from now on (browser.state)."""
    app.page.evaluate("state => { window.__state = state; window.__calls.length = 0; }", state)


def _panel_visible(app, on: bool) -> None:
    app.tab().evaluate("visible => window.postMessage({channel: 'uefn-plugin-ui',"
                       " event: {type: 'panel.visibility', visible}}, '*')", on)


def test_a_page_hidden_by_mistake_is_asked_for_again() -> None:
    with ducky() as app:
        page = app.page
        app.wait_strip(["*UEFNDUCKY"])
        tab = app.calls("browser.open")[0]["tab"]

        # On screen: the app is asked how the page is, and nothing else happens.
        page.wait_for_function(f"{ASKED} >= 1")
        assert page.evaluate(HEALS) == 0

        # Hidden with no reason of the app's own (another plugin panel showed): put back.
        _says(app, ok=True, visible=False, hidden_why="hidden")
        page.wait_for_function(f"{HEALS} >= 1")
        assert app.calls("browser.open")[0] == {"tab": tab, "url": ""}

        # The app's own hides are its to undo: Ducky UI over the page, the tab off screen.
        for why in ("covered_by div.sandbox-apps-menu", "ui_cover 1", "tab_off_screen",
                    "another pane shown (plugin:browser:browser#2::t1)"):
            _says(app, ok=True, visible=False, hidden_why=why)
            page.wait_for_function(f"{ASKED} >= 2")
            assert page.evaluate(HEALS) == 0, why

        # A closed page (no pane) is not a hidden one.
        _says(app, ok=False, error="pane not open")
        page.wait_for_function(f"{ASKED} >= 2")
        assert page.evaluate(HEALS) == 0

        # The Browser tab itself off screen: nothing is asked at all.
        _panel_visible(app, False)
        page.wait_for_timeout(100)
        _says(app, ok=True, visible=False, hidden_why="hidden")
        page.wait_for_timeout(4500)
        assert page.evaluate(ASKED) == 0 and page.evaluate(HEALS) == 0

        # Back on screen and still hidden for no reason: put back at once, not at the next tick.
        _panel_visible(app, True)
        page.wait_for_function(f"{HEALS} >= 1", timeout=1000)
