"""A Browser tab nobody looks at asks the app nothing, run in Edge inside a stand-in for Ducky's window.

The page checked where it sits four times a second and how it is every 2 s, also with its
editor tab in the background."""

from __future__ import annotations

from fake_app import MAIN, ducky

BOUNDS = "window.__calls.filter(c => c.method === 'browser.bounds')"


def _panel_visible(app, on: bool) -> None:
    app.tab().evaluate("visible => window.postMessage({channel: 'uefn-plugin-ui',"
                       " event: {type: 'panel.visibility', visible}}, '*')", on)


def test_a_hidden_tab_is_quiet_and_says_where_it_sits_the_moment_it_is_back() -> None:
    with ducky() as app:
        page = app.page
        app.wait_strip(["*UEFNDUCKY"])
        page.wait_for_function(f"{BOUNDS}.length >= 1")
        page.wait_for_timeout(300)
        width = app.calls("browser.bounds")[-1]["width"]

        _panel_visible(app, False)
        page.wait_for_timeout(100)
        page.evaluate("window.__calls.length = 0")
        # Even a panel made smaller while it is off screen tells the app nothing.
        page.evaluate(f"document.querySelector('iframe[data-tab=\"{MAIN}\"]').style.width = '700px'")
        page.wait_for_timeout(5000)
        assert page.evaluate("window.__calls") == []

        _panel_visible(app, True)
        page.wait_for_function(f"{BOUNDS}.length >= 1", timeout=500)
        page.wait_for_timeout(600)
        sent = app.calls("browser.bounds")
        assert len(sent) == 1
        assert sent[0]["visible"] is True and 0 < sent[0]["width"] < width


def test_a_tab_on_screen_still_follows_its_panel() -> None:
    with ducky() as app:
        page = app.page
        app.wait_strip(["*UEFNDUCKY"])
        page.wait_for_function(f"{BOUNDS}.length >= 1")
        page.wait_for_timeout(300)
        page.evaluate("window.__calls.length = 0")

        # Nothing moved: nothing is sent.
        page.wait_for_timeout(1000)
        assert app.calls("browser.bounds") == []

        page.evaluate(f"document.querySelector('iframe[data-tab=\"{MAIN}\"]').style.width = '700px'")
        page.wait_for_function(f"{BOUNDS}.some(c => c.params.width < 700)", timeout=1000)
