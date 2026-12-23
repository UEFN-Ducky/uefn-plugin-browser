"""A page's own window (a sign-in) shows as a page tab. The app makes its page; opening the address
again would start the sign-in over without the page that asked for it."""

from __future__ import annotations

from fake_app import HOME, MAIN, ducky

SIGN_IN = "https://discord.com/oauth2/authorize?client_id=1"


def _first(app) -> str:
    app.wait_strip(["*UEFNDUCKY"])
    return app.calls("browser.open")[0]["tab"]


def _popup(app, opener: str, sub: str = "p7") -> None:
    app.push({"type": "browser_pane_new_window", "pane_id": f"{MAIN}::{opener}", "url": SIGN_IN, "adopted": f"{MAIN}::{sub}"})


def test_the_page_asks_once_whether_the_app_makes_popups_its_tabs() -> None:
    with ducky() as app:
        _first(app)
        app.page.wait_for_function("window.__calls.some(c => c.params.command === 'can_adopt')")
        app.page.wait_for_timeout(300)
        assert len([p for p in app.calls("browser.command") if p.get("command") == "can_adopt"]) == 1


def test_an_adopted_popup_shows_without_opening_its_address() -> None:
    with ducky() as app:
        first = _first(app)
        _popup(app, first)
        app.wait_strip(["UEFNDUCKY", "*discord.com"])
        app.page.wait_for_timeout(300)
        assert app.loaded() == [HOME]  # no browser.open with the sign-in's address
        assert not [p for p in app.calls("browser.open") if p["tab"] == "p7"]
        app.page.wait_for_function("window.__calls.some(c => c.method === 'browser.bounds'"
                                   " && c.params.tab === 'p7' && c.params.visible)")


def test_a_popup_that_closes_itself_returns_to_the_page_that_opened_it() -> None:
    with ducky() as app:
        first = _first(app)
        tab = app.tab()
        tab.click("#newtab")
        app.wait_strip(["UEFNDUCKY", "*UEFNDUCKY"])
        tab.click(".ptab >> nth=0")
        app.wait_strip(["*UEFNDUCKY", "UEFNDUCKY"])
        _popup(app, first)
        app.wait_strip(["UEFNDUCKY", "UEFNDUCKY", "*discord.com"])
        app.push({"type": "browser_pane_close_window", "pane_id": f"{MAIN}::p7"})
        app.wait_strip(["*UEFNDUCKY", "UEFNDUCKY"])


def test_a_popup_closed_by_hand_returns_to_its_opener_too() -> None:
    with ducky() as app:
        first = _first(app)
        tab = app.tab()
        tab.click("#newtab")
        app.wait_strip(["UEFNDUCKY", "*UEFNDUCKY"])
        tab.click(".ptab >> nth=0")
        app.wait_strip(["*UEFNDUCKY", "UEFNDUCKY"])
        _popup(app, first)
        app.wait_strip(["UEFNDUCKY", "UEFNDUCKY", "*discord.com"])
        tab.click(".ptab.is-active .ptab-close")
        app.wait_strip(["*UEFNDUCKY", "UEFNDUCKY"])  # not the tab next to it


def test_only_a_popup_closes_when_the_app_says_its_window_closed() -> None:
    with ducky() as app:
        first = _first(app)
        app.push({"type": "browser_pane_close_window", "pane_id": f"{MAIN}::{first}"})
        app.page.wait_for_timeout(300)
        app.wait_strip(["*UEFNDUCKY"])


def test_without_adopted_a_new_window_opens_its_address_as_before() -> None:
    with ducky() as app:
        first = _first(app)
        app.push({"type": "browser_pane_new_window", "pane_id": f"{MAIN}::{first}", "url": "https://example.com"})
        app.wait_strip(["UEFNDUCKY", "*EXAMPLE"])
        assert app.loaded() == [HOME, "https://example.com"]


def test_a_popup_is_not_saved_with_the_window() -> None:
    with ducky() as app:
        first = _first(app)

        def window() -> dict:
            return app.saved("windows").get("windows", {}).get(MAIN) or {}

        app.wait_saved(lambda: [t["url"] for t in window().get("tabs", [])] == [HOME])
        _popup(app, first)
        app.push({"type": "browser_pane_state", "pane_id": f"{MAIN}::p7", "url": SIGN_IN, "title": "Discord",
                  "ready": True, "loading": False})
        app.wait_strip(["UEFNDUCKY", "*Discord"])
        app.page.wait_for_timeout(1500)
        assert [t["url"] for t in window()["tabs"]] == [HOME]
        assert window()["active"] == first  # the page it came from, not the popup
