"""A Browser tab nobody looks at asks the app nothing, run in Edge inside a stand-in for Ducky's window.

The page checked where it sits four times a second and how it is every 2 s, also with its
editor tab in the background."""

from __future__ import annotations

from fake_app import MAIN, ducky

BOUNDS = "window.__calls.filter(c => c.method === 'browser.bounds')"


def _panel_visible(app, on: bool) -> None:
    app.tab().evaluate("visible => window.postMessage({channel: 'uefn-plugin-ui',"
                       " event: {type: 'panel.visibility', visible}}, '*')", on)


def _settled(app) -> None:
    """The page said where it sits and every answer of the app is in: nothing more comes."""
    app.wait_strip(["*UEFNDUCKY"])
    app.page.wait_for_function(f"{BOUNDS}.length >= 1")
    seen = 0
    while (now := len(app.page.evaluate("window.__calls"))) != seen:
        seen = now
        app.page.wait_for_timeout(600)


def test_a_hidden_tab_is_quiet_and_says_where_it_sits_the_moment_it_is_back() -> None:
    with ducky() as app:
        page = app.page
        _settled(app)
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


SHOW = """(id) => { const el = document.createElement('div'); el.id = id; el.textContent = id;
    el.style.cssText = 'width:200px;height:100px'; window.__closed = window.__closed || [];
    showOver(el, () => window.__closed.push(id)); }"""


def _over(app, name: str = "mine"):
    """Something of ours over the page: what the app was told last."""
    app.wait_strip(["*UEFNDUCKY"])
    app.page.wait_for_timeout(400)
    app.tab().evaluate(SHOW, name)
    app.page.wait_for_timeout(400)
    return app.calls("browser.bounds")[-1]


def test_what_lies_over_the_page_is_a_hole_in_it() -> None:
    with ducky() as app:
        sent = _over(app)
        assert sent["visible"] is True and len(sent["holes"]) == 1
        assert (sent["holes"][0]["width"], sent["holes"][0]["height"]) == (200, 100)
        app.tab().evaluate("hideOver()")
        app.page.wait_for_timeout(400)
        assert app.calls("browser.bounds")[-1]["holes"] == []
        assert app.tab().evaluate("window.__closed") == ["mine"]


def test_an_app_without_holes_hides_the_page_meanwhile() -> None:
    with ducky(holes=False) as app:
        assert _over(app)["visible"] is False
        app.tab().evaluate("hideOver()")
        app.page.wait_for_timeout(400)
        assert app.calls("browser.bounds")[-1]["visible"] is True


def test_a_list_that_closes_keeps_an_older_apps_page_away_until_it_is_gone() -> None:
    with ducky(holes=False) as app:
        _over(app)
        app.page.evaluate("window.__calls.length = 0")
        app.tab().evaluate("() => { hideOver(); reportBounds(); }")
        app.page.wait_for_timeout(400)
        assert [b["visible"] for b in app.calls("browser.bounds")] == [False, True]


def test_it_goes_with_escape_a_press_outside_another_one_and_another_tab() -> None:
    with ducky() as app:
        _over(app, "a")
        tab = app.tab()
        tab.click("#a")  # a press inside keeps it
        assert tab.is_visible("#a")
        tab.press("body", "Escape")
        assert tab.evaluate("window.__closed") == ["a"]

        tab.evaluate(SHOW, "b")
        tab.click("#content", position={"x": 20, "y": 300})
        assert tab.evaluate("window.__closed") == ["a", "b"]

        tab.evaluate(SHOW, "c")
        tab.evaluate(SHOW, "d")  # one at a time
        assert tab.evaluate("window.__closed") == ["a", "b", "c"]
        assert tab.is_visible("#d") and tab.query_selector("#c") is None

        tab.evaluate("openTab('https://a.com')")
        assert tab.evaluate("window.__closed") == ["a", "b", "c", "d"]
        tab.evaluate("hideOver()")  # nothing there any more: nobody is told twice
        assert tab.evaluate("window.__closed") == ["a", "b", "c", "d"]


def test_a_second_press_on_its_button_closes_it() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab = app.tab()
        # A button of the test's own in the menu's place: ui/menu.js has its own handler.
        tab.evaluate("show => { const b = els.menu.cloneNode(true); els.menu.replaceWith(b); els.menu = b;"
                     " b.addEventListener('click', () => (0, eval)(show)('m')); }", SHOW)
        tab.click("#menu")
        assert tab.is_visible("#m")
        tab.click("#menu")
        assert tab.evaluate("window.__closed") == ["m"]  # told at once, seen a moment longer
        tab.wait_for_selector("#m", state="detached")
        tab.click("#menu")
        assert tab.is_visible("#m")


def test_a_tab_on_screen_still_follows_its_panel() -> None:
    with ducky() as app:
        page = app.page
        _settled(app)
        page.evaluate("window.__calls.length = 0")

        # Nothing moved: nothing is sent.
        page.wait_for_timeout(1000)
        assert app.calls("browser.bounds") == []

        page.evaluate(f"document.querySelector('iframe[data-tab=\"{MAIN}\"]').style.width = '700px'")
        page.wait_for_function(f"{BOUNDS}.some(c => c.params.width < 700)", timeout=1000)
