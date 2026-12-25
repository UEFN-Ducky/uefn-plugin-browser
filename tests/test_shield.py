"""The ad blocker with the app's built-in rules, run in Edge inside a stand-in for Ducky's window.

Built-in rules don't say how many requests they stopped: the menu's switch (tests/test_menu.py)
shows on or off, and the number only with the older blocker (`basic`) or an app from before
`state.shield`."""

from __future__ import annotations

import json

from fake_app import MAIN, ducky

RELOADS = "window.__calls.filter(c => c.params && c.params.command === 'reload').length"


def _page(app):
    """The Browser tab, and a way to say how the page on screen is (browser_pane_state)."""
    app.wait_strip(["*UEFNDUCKY"])
    pane = f"{MAIN}::{app.calls('browser.open')[0]['tab']}"

    def state(url: str, **more) -> None:
        app.push({"type": "browser_pane_state", "pane_id": pane, "url": url, "ready": True, **more})
        app.tab().wait_for_function("url => currentUrl === url", arg=url)

    return app.tab(), state


def test_built_in_rules_say_on_or_off_and_no_number() -> None:
    with ducky(saved={"shield": {"v": 1, "off": ["news.com"]}}) as app:
        tab, state = _page(app)
        state("https://shop.com/", shield="on", blocked=4)
        assert tab.evaluate("shieldInfo()") == {"site": "shop.com", "on": True, "count": 0, "basic": False}
        state("https://www.news.com/story", shield="off")
        assert tab.evaluate("shieldInfo()") == {"site": "news.com", "on": False, "count": 0, "basic": False}


def test_the_basic_blocker_still_counts() -> None:
    with ducky(saved={"shield": {"v": 1, "off": ["news.com"]}}) as app:
        tab, state = _page(app)
        state("https://shop.com/", shield="basic", blocked=7)
        assert tab.evaluate("shieldInfo()") == {"site": "shop.com", "on": True, "count": 7, "basic": True}
        state("https://news.com/", shield="basic", blocked=2)
        assert tab.evaluate("shieldInfo()") == {"site": "news.com", "on": False, "count": 0, "basic": True}


def test_an_older_app_says_the_count_or_nothing_at_all() -> None:
    with ducky(saved={"shield": {"v": 1, "off": ["news.com"]}}) as app:
        tab, state = _page(app)
        state("https://shop.com/")  # no blocker there: nothing to switch
        assert tab.evaluate("shieldInfo()") is None
        state("https://shop.com/a", blocked=3)
        assert tab.evaluate("shieldInfo()") == {"site": "shop.com", "on": True, "count": 3, "basic": False}
        state("https://news.com/", blocked=1)
        assert tab.evaluate("shieldInfo()") == {"site": "news.com", "on": False, "count": 0, "basic": False}


def test_the_page_reloads_once_the_app_has_the_new_list() -> None:
    with ducky() as app:
        tab, state = _page(app)
        state("https://shop.com/checkout", shield="on")
        # The app takes its time to put the rules in.
        app.page.evaluate("() => { window.__answers['browser.command'] = new Promise((done) => { window.__release = done; }); }")
        tab.evaluate("() => { toggleShield(); toggleShield(); }")  # the second press waits for nothing and changes nothing
        app.wait_saved(lambda: app.saved("shield").get("off") == ["shop.com"])
        app.page.wait_for_function("window.__calls.some(c => c.params.command === 'shield' && c.params.off.includes('shop.com'))")
        app.page.wait_for_timeout(800)
        assert app.page.evaluate(RELOADS) == 0

        app.page.evaluate("() => window.__release({ ok: true })")
        app.page.wait_for_function(f"{RELOADS} === 1", timeout=500)
        app.page.wait_for_timeout(300)
        assert app.page.evaluate(RELOADS) == 1
        assert tab.evaluate("shieldInfo().on") is False

        app.restart()  # still off there tomorrow
        app.page.wait_for_function("window.__calls.some(c => c.params.command === 'shield'"
                                   " && c.params.off.includes('shop.com'))")


def test_an_app_that_never_answers_still_gets_its_reload() -> None:
    with ducky() as app:
        tab, state = _page(app)
        state("https://shop.com/", shield="on")
        app.page.evaluate("() => { window.__answers['browser.command'] = new Promise(() => {}); }")
        tab.evaluate("() => { toggleShield(); }")
        app.page.wait_for_timeout(1500)
        assert app.page.evaluate(RELOADS) == 0
        app.page.wait_for_function(f"{RELOADS} === 1", timeout=1500)


def test_a_choice_that_could_not_be_saved_says_so() -> None:
    with ducky(refusals=True) as app:
        tab, state = _page(app)
        state("https://shop.com/", shield="on")
        # The window's own save done first: its failure would be said instead.
        app.wait_saved(lambda: "shop.com" in json.dumps(app.saved("windows")))
        app.disk.refuse = "Plugin data is locked."
        tab.evaluate("() => { window.__notes = []; window.note = (text) => { window.__notes.push(text); }; toggleShield(); }")
        tab.wait_for_function("window.__notes.some(text => text.startsWith(\"This choice couldn't be saved\"))")
        # Off for now all the same: the launcher has it and the page reloads.
        app.page.wait_for_function(f"{RELOADS} === 1")
        assert [p["off"] for p in app.calls("browser.command") if p["command"] == "shield"][-1] == ["shop.com"]
