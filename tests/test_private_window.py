"""A private window says so and leaves nothing behind: no saved pages, no history."""

from __future__ import annotations

from fake_app import HOME, MAIN, ducky

PRIVATE = f"{MAIN}~private"
REFUSED = "This page asked for: camera. Refused, because it wasn't on screen."


def _window(url: str) -> dict:
    return {"tabs": [{"id": "p0", "url": url, "title": "A"}], "active": "p0", "at": 1}


def _state(app, pane: str, url: str, title: str, **more) -> None:
    app.push({"type": "browser_pane_state", "pane_id": pane, "url": url, "title": title, "ready": True, "loading": False, **more})


def _label(tab) -> dict:
    return tab.evaluate("""() => { const l = document.getElementById("private-label");
        return { shown: getComputedStyle(l).display !== "none", text: l.textContent, small: l.classList.contains("small"),
                 title: l.title, tinted: document.getElementById("app").classList.contains("is-private") }; }""")


def test_a_private_window_leaves_no_pages_and_no_history() -> None:
    saved = {"windows": {"v": 1, "windows": {MAIN: _window("https://mine.com")}}, "shield": {"v": 1, "off": ["news.com"]}}
    # The app's private pages say `private` in every state; these states come from the test alone.
    with ducky(tabs=(PRIVATE,), saved=saved, answers={"browser.open": {"ok": True}}) as app:
        app.wait_strip(["*uefnducky.org"], PRIVATE)  # none of the normal window's pages
        pane = f"{PRIVATE}::{app.calls('browser.open')[0]['tab']}"
        _state(app, pane, "https://a.com/", "A", private=True)
        _state(app, pane, "https://b.com/", "B", private=True, can_back=True)
        app.wait_strip(["*B"], PRIVATE)
        app.page.wait_for_timeout(3000)  # past the time a visit and a window take to be saved
        assert app.saved("windows") == saved["windows"]
        assert app.saved("history").get("rows", []) == []
        # The sites the blocker is off for still reach the launcher.
        assert [p["off"] for p in app.calls("browser.command") if p.get("command") == "shield"][-1] == ["news.com"]
        label = _label(app.tab(PRIVATE))
        assert label["shown"] and label["text"] == "Private" and label["tinted"] and not label["small"]


def test_a_normal_window_shows_no_private_label() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        label = _label(app.tab())
        assert not label["shown"] and not label["tinted"]


def test_pages_private_by_choice_get_the_small_label() -> None:
    with ducky(prefs={"logins": "private"}) as app:
        app.wait_strip(["*UEFNDUCKY"])
        label = _label(app.tab())
        assert label == {"shown": True, "text": "Private", "small": True, "tinted": False,
                         "title": "Logins aren't kept: Browser settings, Logins"}


def test_the_site_bubble_says_what_was_refused() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab = app.tab()
        pane = f"{MAIN}::{app.calls('browser.open')[0]['tab']}"
        _state(app, pane, HOME, "UEFNDUCKY")
        tab.click("#sec")
        tab.wait_for_selector("#site-info.is-open")
        assert tab.is_hidden("#si-refused")
        tab.click("#si-done")

        _state(app, pane, HOME, "UEFNDUCKY", refused=["camera"])
        tab.click("#sec")
        tab.wait_for_selector("#site-info.is-open")
        assert tab.text_content(".si-refused") == REFUSED
