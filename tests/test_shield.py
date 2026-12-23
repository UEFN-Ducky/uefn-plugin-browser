"""The shield button with the app's built-in blocker, run in Edge inside a stand-in for Ducky's window.

Built-in rules don't say how many requests they stopped: the button shows on or off, and the
number only with the older blocker (`basic`) or an app from before `state.shield`."""

from __future__ import annotations

import json

from fake_app import MAIN, ducky

SHOWN = "getComputedStyle(document.getElementById('shield')).display !== 'none'"
RELOADS = "window.__calls.filter(c => c.params && c.params.command === 'reload').length"


def _page(app):
    """The Browser tab, and a way to say how the page on screen is (browser_pane_state)."""
    app.wait_strip(["*UEFNDUCKY"])
    pane = f"{MAIN}::{app.calls('browser.open')[0]['tab']}"

    def state(url: str, **more) -> None:
        app.push({"type": "browser_pane_state", "pane_id": pane, "url": url, "ready": True, **more})

    return app.tab(), state


def _looks(tab) -> dict:
    return tab.evaluate("""() => { const b = document.getElementById('shield');
        return { off: b.classList.contains('off'), count: document.getElementById('shield-count').textContent,
                 title: b.title }; }""")


def test_built_in_rules_show_on_or_off_and_no_number() -> None:
    with ducky(saved={"shield": {"v": 1, "off": ["news.com"]}}) as app:
        tab, state = _page(app)
        state("https://shop.com/", shield="on", blocked=4)
        tab.wait_for_function(f"{SHOWN} && document.getElementById('shield').title.startsWith('Ads and trackers are')")
        assert _looks(tab) == {"off": False, "count": "",
                               "title": "Ads and trackers are blocked here. Click if this site doesn't work right."}

        state("https://www.news.com/story", shield="off")
        tab.wait_for_function("document.getElementById('shield').classList.contains('off')")
        assert _looks(tab) == {"off": True, "count": "", "title": "Allowed on news.com. Click to block them again."}


def test_the_basic_blocker_still_counts() -> None:
    with ducky(saved={"shield": {"v": 1, "off": ["news.com"]}}) as app:
        tab, state = _page(app)
        state("https://shop.com/", shield="basic", blocked=7)
        tab.wait_for_function("document.getElementById('shield-count').textContent === '7'")
        assert _looks(tab) == {"off": False, "count": "7", "title": "Basic blocking. 7 ads and trackers blocked on"
                               " this page. Click if this site doesn't work right."}

        state("https://news.com/", shield="basic", blocked=2)
        tab.wait_for_function("document.getElementById('shield').classList.contains('off')")
        assert _looks(tab)["title"] == "Basic blocking. Allowed on news.com. Click to block them again."


def test_an_older_app_gets_the_button_as_before() -> None:
    with ducky(saved={"shield": {"v": 1, "off": ["news.com"]}}) as app:
        tab, state = _page(app)
        # No blocker there at all: no count, no button.
        state("https://shop.com/")
        tab.wait_for_function(f"!({SHOWN})")
        state("https://shop.com/", blocked=3)
        tab.wait_for_function(SHOWN)
        assert _looks(tab) == {"off": False, "count": "3",
                               "title": "3 ads and trackers blocked on this page. Click if shop.com doesn't work right."}
        state("https://news.com/", blocked=1)
        tab.wait_for_function("document.getElementById('shield').classList.contains('off')")
        assert _looks(tab)["title"] == "Ads and trackers allowed on news.com. Click to block them again."


def test_the_page_reloads_once_the_app_has_the_new_list() -> None:
    with ducky() as app:
        tab, state = _page(app)
        state("https://shop.com/checkout", shield="on")
        tab.wait_for_function(SHOWN)
        # The app takes its time to put the rules in.
        app.page.evaluate("() => { window.__answers['browser.command'] = new Promise((done) => { window.__release = done; }); }")
        tab.click("#shield")
        app.wait_saved(lambda: app.saved("shield").get("off") == ["shop.com"])
        app.page.wait_for_function("window.__calls.some(c => c.params.command === 'shield' && c.params.off.includes('shop.com'))")
        app.page.wait_for_timeout(800)
        assert app.page.evaluate(RELOADS) == 0

        app.page.evaluate("() => window.__release({ ok: true })")
        app.page.wait_for_function(f"{RELOADS} === 1", timeout=500)
        assert tab.evaluate("document.getElementById('shield').classList.contains('off')")

        app.restart()  # still off there tomorrow
        app.page.wait_for_function("window.__calls.some(c => c.params.command === 'shield'"
                                   " && c.params.off.includes('shop.com'))")


def test_an_app_that_never_answers_still_gets_its_reload() -> None:
    with ducky() as app:
        tab, state = _page(app)
        state("https://shop.com/", shield="on")
        tab.wait_for_function(SHOWN)
        app.page.evaluate("() => { window.__answers['browser.command'] = new Promise(() => {}); }")
        tab.click("#shield")
        app.page.wait_for_timeout(1500)
        assert app.page.evaluate(RELOADS) == 0
        app.page.wait_for_function(f"{RELOADS} === 1", timeout=1500)


def test_a_choice_that_could_not_be_saved_says_so() -> None:
    with ducky(refusals=True) as app:
        tab, state = _page(app)
        state("https://shop.com/", shield="on")
        tab.wait_for_function(SHOWN)
        # The window's own save done first: its failure would say "Tabs couldn't be saved" instead.
        app.wait_saved(lambda: "shop.com" in json.dumps(app.saved("windows")))
        app.disk.refuse = "Plugin data is locked."
        tab.click("#shield")
        tab.wait_for_function("document.getElementById('savenote').textContent"
                              ".startsWith(\"This choice couldn't be saved\")")
        # Off for now all the same: the launcher has it and the page reloads.
        app.page.wait_for_function(f"{RELOADS} === 1")
        assert [p["off"] for p in app.calls("browser.command") if p["command"] == "shield"][-1] == ["shop.com"]
