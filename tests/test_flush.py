"""The Browser reaches the edges of a focus window and keeps its gap in Ducky's main one."""

from __future__ import annotations

from fake_app import ORIGIN, ducky

GAPS = """() => { const r = els.content.getBoundingClientRect();
    return [r.left, innerWidth - r.right, innerHeight - r.bottom]; }"""
FLUSH = "els.app.classList.contains('is-flush')"


def _say(tab, **window) -> None:
    tab.evaluate("w => window.postMessage({channel: 'uefn-plugin-ui', event: {type: 'panel.window', ...w}}, '*')", window)


def test_a_focus_window_has_no_gap_and_the_main_one_gets_it_back() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab = app.tab()
        app.page.wait_for_timeout(300)
        before = tab.evaluate(GAPS)
        assert min(before) > 0

        _say(tab, focus=True, zen=False)
        tab.wait_for_function(FLUSH)
        assert tab.evaluate(GAPS) == [0, 0, 0]
        assert tab.evaluate("getComputedStyle(els.app).borderRadius") == "0px"
        # The native page goes along at once.
        app.page.wait_for_function("window.__calls.filter(c => c.method === 'browser.bounds').at(-1).params.x === 0")

        _say(tab, focus=False, zen=False)
        tab.wait_for_function(f"!{FLUSH}")
        assert tab.evaluate(GAPS) == before


def test_zen_also_drops_the_line_under_the_toolbar() -> None:
    line = "getComputedStyle(els.toolbar).borderBottomStyle"
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab = app.tab()
        _say(tab, focus=True, zen=False)
        tab.wait_for_function(FLUSH)
        assert tab.evaluate(line) == "solid"
        _say(tab, focus=True, zen=True)
        tab.wait_for_function(f"{line} === 'none'")
        assert tab.evaluate(GAPS) == [0, 0, 0]


def test_the_app_is_asked_at_the_start() -> None:
    with ducky(answers={"window.get": {"focus": True, "zen": False}}) as app:
        app.wait_strip(["*UEFNDUCKY"])
        app.tab().wait_for_function(FLUSH)
        assert len(app.calls("window.get")) == 1


def test_an_older_app_is_known_by_the_windows_address() -> None:
    with ducky() as app:  # its answer to window.get says nothing of a window
        app.wait_strip(["*UEFNDUCKY"])
        assert not app.tab().evaluate(FLUSH)
        app.page.goto(f"{ORIGIN}/?wid=main&focus=f1")
        app.wait_strip(["*UEFNDUCKY"])
        app.page.wait_for_timeout(300)
        assert app.tab().evaluate(FLUSH)
        _say(app.tab(), focus=False, zen=False)  # what the app says wins
        app.tab().wait_for_function(f"!{FLUSH}")
