"""The Browser page's tab strip, run in Edge inside a stand-in for Ducky's window."""

from __future__ import annotations

from fake_app import HOME, MAIN, ducky


def _marks(tab) -> list[str]:
    return tab.eval_on_selector_all(".ptab", "els => els.map(e => e.className.includes('is-active') ? '*' : '-')")


def _wait_tabs(tab, count: int) -> None:
    tab.wait_for_function("n => document.querySelectorAll('.ptab').length === n", arg=count)


def test_a_reopened_window_brings_back_its_tabs_and_loads_only_the_one_shown() -> None:
    saved = {"v": 1, "windows": {MAIN: {"active": "p2", "at": 1, "tabs": [
        {"id": "p1", "url": "https://a.com/", "title": "A"}, {"id": "p2", "url": "https://b.com/", "title": "B"}]}}}
    with ducky(saved={"windows": saved}) as app:
        app.wait_strip(["A", "*B"])
        app.page.wait_for_timeout(200)
        assert app.loaded() == ["https://b.com/"]  # the tab left asleep makes no page until it is shown

        tab = app.tab()
        tab.click(".ptab >> nth=0")
        app.wait_strip(["*A", "B"])
        app.page.wait_for_timeout(200)
        assert app.loaded() == ["https://b.com/", "https://a.com/"]

        # Every change is saved under the window; closing its last page forgets it.
        def window() -> dict:
            return app.saved("windows")["windows"].get(MAIN) or {"active": None, "tabs": []}

        app.wait_saved(lambda: window()["active"] == "p1")
        tab.click(".ptab.is-active .ptab-close")
        app.wait_saved(lambda: [t["id"] for t in window()["tabs"]] == ["p2"])
        tab.click(".ptab.is-active .ptab-close")
        app.wait_saved(lambda: not window()["tabs"])


def test_the_shield_shows_blocked_count_and_turns_blocking_off_per_site() -> None:
    with ducky(saved={"shield": {"v": 1, "off": ["news.com"]}}) as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab = app.tab()
        calls = [(c["method"], c["params"]) for c in app.page.evaluate("window.__calls")]
        # The saved sites reach the launcher before the first page opens.
        first = next(i for i, (method, p) in enumerate(calls) if p.get("command") == "shield")
        assert calls[first][1]["off"] == ["news.com"]
        assert first < next(i for i, (method, _) in enumerate(calls) if method == "browser.open")
        pane = f"{MAIN}::{app.calls('browser.open')[0]['tab']}"

        def state(url: str, blocked: int | None) -> None:
            app.push({"type": "browser_pane_state", "pane_id": pane, "url": url, "ready": True, "blocked": blocked})

        # An app without the blocker sends no count: the button stays hidden.
        state("https://www.news.com/", None)
        shown = "getComputedStyle(document.getElementById('shield')).display !== 'none'"
        tab.wait_for_function(f"!({shown})")
        state("https://www.news.com/story", 3)
        tab.wait_for_function(shown)
        tab.wait_for_function("document.getElementById('shield').classList.contains('off')")
        state("https://shop.com/", 5)
        tab.wait_for_function("!document.getElementById('shield').classList.contains('off')"
                              " && document.getElementById('shield-count').textContent === '5'")

        tab.click("#shield")
        app.wait_saved(lambda: app.saved("shield")["off"] == ["news.com", "shop.com"])
        app.page.wait_for_function("window.__calls.some(c => c.params.command === 'reload')")
        assert [p["off"] for p in app.calls("browser.command") if p["command"] == "shield"][-1] == ["news.com", "shop.com"]

        app.restart()  # still off for them
        app.page.wait_for_function("window.__calls.some(c => c.params.command === 'shield' && c.params.off.length === 2)")


BUTTONS = """() => { const m = document.getElementById('menu');
    return { gear: !!document.getElementById('settings'), dots: !!m.querySelector('svg'), text: m.textContent,
             color: m.style.background, size: m.offsetWidth,
             puzzle: getComputedStyle(document.getElementById('extensions')).display !== 'none',
             last: m.parentElement.lastElementChild === m }; }"""
WORK = {"id": "abcdef", "name": "work", "color": "rgb(40, 80, 160)"}
NEW_APP = {"profile": WORK, "profiles": [WORK], "features": ["profiles", "extensions"]}


def test_the_menu_button_shows_dots_on_todays_app_and_the_profile_on_a_new_one() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab = app.tab()
        now = tab.evaluate(BUTTONS)
        assert now["dots"] and not now["puzzle"] and not now["gear"] and now["last"] and now["color"] == ""

        tab.evaluate("d => takeProfiles(d)", NEW_APP)
        now = tab.evaluate(BUTTONS)
        assert now["text"] == "W" and not now["dots"] and now["puzzle"]
        assert now["color"] == WORK["color"] and now["size"] == 22


def test_a_private_window_shows_neither_profile_nor_extensions() -> None:
    private = f"{MAIN}~private1"
    with ducky(tabs=(private,)) as app:
        app.wait_strip(["*UEFNDUCKY"], private)
        app.tab(private).evaluate("d => takeProfiles(d)", NEW_APP)
        now = app.tab(private).evaluate(BUTTONS)
        assert now["dots"] and not now["puzzle"]


def test_an_extensions_window_never_becomes_a_tab() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab = app.tab()
        tab.evaluate("() => { window.__ext = []; window.onExtensionWindow = (ev) => window.__ext.push(ev.type); }")
        for kind in ("browser_pane_state", "browser_pane_close_window"):
            app.push({"type": kind, "pane_id": f"{MAIN}::xpopup", "url": "https://x.com", "title": "X"})
        tab.wait_for_function("window.__ext.length === 2")
        assert tab.evaluate("window.__ext") == ["browser_pane_state", "browser_pane_close_window"]
        assert app.strip() == ["*UEFNDUCKY"]


def _two_tabs(app) -> tuple:
    """The homepage and a second page tab, both loaded; the page, and the first one's native page."""
    tab = app.tab()
    app.wait_strip(["*UEFNDUCKY"])
    tab.click("#newtab")
    app.wait_strip(["UEFNDUCKY", "*UEFNDUCKY"])
    app.page.wait_for_timeout(200)
    return tab, f"{MAIN}::{app.calls('browser.open')[0]['tab']}"


def _titled(app, pane: str, title: str) -> None:
    app.push({"type": "browser_pane_state", "pane_id": pane, "url": HOME, "title": title, "ready": True, "loading": False})


def test_a_page_event_between_press_and_release_never_loses_the_click() -> None:
    with ducky() as app:
        tab, pane = _two_tabs(app)
        box = tab.wait_for_selector(".ptab-close >> nth=0").bounding_box()
        app.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        app.page.mouse.down()
        _titled(app, pane, "New title")
        app.wait_strip(["New title", "*UEFNDUCKY"])
        app.page.mouse.up()
        app.wait_strip(["*UEFNDUCKY"])


def test_a_longer_title_moves_nothing_under_the_mouse() -> None:
    with ducky() as app:
        tab, pane = _two_tabs(app)
        spots = "[...document.querySelectorAll('.ptab-close, #newtab')].map(e => Math.round(e.getBoundingClientRect().x))"
        before = tab.evaluate(spots)
        _titled(app, pane, "A page with a title much longer than the one it had")
        app.wait_strip(["A page with a title much longer than the one it had", "*UEFNDUCKY"])
        assert tab.evaluate(spots) == before
        # Many tabs still share the strip instead of running out of it.
        for n in range(3, 13):
            tab.click("#newtab")
            _wait_tabs(tab, n)
        assert tab.evaluate("document.querySelector('#newtab').getBoundingClientRect().right <= innerWidth")


def test_a_page_that_blinks_its_title_keeps_its_tab_element() -> None:
    with ducky() as app:
        tab, pane = _two_tabs(app)
        app.page.wait_for_timeout(2500)
        app.disk.saves.clear()
        tab.evaluate("document.querySelector('.ptab').mine = true")
        for n in range(50):
            _titled(app, pane, f"({n % 2}) Chat")
        app.wait_strip(["(1) Chat", "*UEFNDUCKY"])
        app.page.wait_for_timeout(700)
        assert tab.evaluate("document.querySelector('.ptab').mine") is True
        assert app.disk.saves.count("windows") <= 1


def test_a_tab_closes_with_a_middle_click_and_with_the_keyboard() -> None:
    with ducky() as app:
        tab, _ = _two_tabs(app)
        tab.click("#newtab")
        _wait_tabs(tab, 3)
        tab.click(".ptab >> nth=0", button="middle")
        _wait_tabs(tab, 2)
        assert _marks(tab) == ["-", "*"]
        tab.press("#newtab", "Control+w")
        _wait_tabs(tab, 1)
        assert _marks(tab) == ["*"]


def test_page_tabs_open_switch_close_and_follow_agents() -> None:
    with ducky() as app:
        tab = app.tab()
        _wait_tabs(tab, 1)
        assert _marks(tab) == ["*"]

        tab.click("#newtab")
        _wait_tabs(tab, 2)
        assert _marks(tab) == ["-", "*"]
        app.page.wait_for_function("window.__calls.filter(c => c.method === 'browser.open').length === 2")
        opened = [p["tab"] for p in app.calls("browser.open")]
        assert len(set(opened)) == 2
        # The tab left behind is hidden on the host; the new one is pinned visible.
        assert any(b["tab"] == opened[0] and b["visible"] is False for b in app.calls("browser.bounds"))
        app.page.wait_for_function("id => window.__calls.some(c => c.method === 'browser.bounds'"
                                   " && c.params.tab === id && c.params.visible)", arg=opened[1])

        tab.click(".ptab >> nth=0")
        assert _marks(tab) == ["*", "-"]

        # An agent's browser_new_tab / browser_close_tab arrive as tab commands.
        app.push({"type": "browser_tab_command", "pane_id": MAIN, "action": "new", "tab": "agent1", "url": "https://x.com"})
        _wait_tabs(tab, 3)
        assert _marks(tab) == ["-", "-", "*"]
        app.push({"type": "browser_tab_command", "pane_id": MAIN, "action": "close", "tab": "agent1"})
        _wait_tabs(tab, 2)
        app.page.wait_for_function("window.__calls.some(c => c.method === 'browser.close' && c.params.tab === 'agent1')")

        # A popup from a page opens as a page tab here, not a new Ducky tab.
        app.push({"type": "browser_pane_new_window", "pane_id": f"{MAIN}::x", "url": "https://example.com"})
        _wait_tabs(tab, 3)

        # The host's snapshot stands in for the page while Ducky UI covers it.
        for data, on in (("data:image/gif;base64,R0lGODlhAQABAAAAACw=", True), ("", False)):
            tab.evaluate("data => window.postMessage({channel: 'uefn-plugin-ui', event: {type: 'browser_pane_snapshot', data}}, '*')", data)
            tab.wait_for_function("on => document.getElementById('snap').classList.contains('is-on') === on", arg=on)

        # Closing the last tab closes the Browser editor tab.
        for _ in range(3):
            tab.click(".ptab.is-active .ptab-close")
        app.page.wait_for_selector(f'[data-tab-id="{MAIN}"]', state="detached")
