"""The header button's list of Browser windows (ui/boot.js), run in Edge inside a stand-in for Ducky's window."""

from __future__ import annotations

from fake_app import MAIN, ducky

OPEN = f"{MAIN}~open1"
GONE = f"{MAIN}~gone1"
SAVED = {"windows": {"v": 1, "windows": {
    OPEN: {"at": 2, "active": "a", "tabs": [
        {"id": "a", "url": "https://a.com/", "title": "A"}, {"id": "b", "url": "https://b.com/", "title": "B"}]},
    GONE: {"at": 1, "active": "c", "tabs": [
        {"id": "c", "url": "https://www.c.com/x", "title": ""}, {"id": "d", "url": "https://d.com/", "title": "D"}]},
    "plugin:other:x": {"at": 3, "tabs": [{"id": "z", "url": "https://z.com/"}]},
}}}


def _texts(app, selector: str) -> list[str]:
    app.page.wait_for_selector(".browser-win-menu")
    return app.page.eval_on_selector_all(selector, "els => els.map(e => e.textContent)")


def _menu_closed(app) -> bool:
    return app.page.query_selector(".browser-win-menu") is None


def test_the_globe_lists_open_and_closed_windows_with_their_page_tabs() -> None:
    with ducky(saved=SAVED, tabs=(OPEN,)) as app:
        app.wait_strip(["*A", "B"], OPEN)
        page = app.page
        page.click(".plugin-header-btn")
        # Open windows first; another plugin's key is never listed.
        assert _texts(app, ".browser-win-head") == ["A2 tabs", "c.comclosed×"]
        assert _texts(app, ".browser-win-page") == ["A", "B", "c.com", "D"]

        # A page of an open window: its tab comes to the front and switches to that page.
        page.click('.browser-win-page[data-page="b"]')
        assert page.evaluate("window.__activated") == [OPEN] and _menu_closed(app)
        app.wait_strip(["A", "*B"], OPEN)

        # A page of a closed window: it opens again under its own id, on that page.
        page.click(".plugin-header-btn")
        page.click('.browser-win-page[data-page="d"]')
        assert page.evaluate("window.__opened") == [GONE]
        app.wait_strip(["c.com", "*D"], GONE)
        page.wait_for_timeout(200)
        assert app.loaded(GONE) == ["https://d.com/"]
        page.click(f'[data-tab-id="{GONE}"] .editor-tab-close-btn')

        # Forget a closed window; then a new one gets a fresh id.
        page.click(".plugin-header-btn")
        page.click(".browser-win-forget")
        assert _texts(app, ".browser-win-head") == ["B2 tabs"]
        app.wait_saved(lambda: GONE not in app.saved("windows")["windows"], "forgetting the window")
        page.click(".browser-win-new")
        new = page.evaluate("window.__opened")[1]
        assert new.startswith(f"{MAIN}~") and len(new) == len(MAIN) + 7 and new[-6:].isalnum()

        # Escape closes the list.
        page.click(".plugin-header-btn")
        page.wait_for_selector(".browser-win-menu")
        page.keyboard.press("Escape")
        assert _menu_closed(app)


def test_with_no_window_yet_the_globe_opens_the_browser_straight_away() -> None:
    with ducky(tabs=()) as app:
        app.page.click(".plugin-header-btn")
        app.page.wait_for_function("window.__opened.length === 1")
        assert app.page.evaluate("window.__opened") == [MAIN] and _menu_closed(app)


def test_windows_that_cannot_be_read_yet_are_said_not_dropped() -> None:
    with ducky(saved=SAVED, tabs=(), locked=True) as app:
        app.page.click(".plugin-header-btn")
        assert _texts(app, ".browser-win-note")[0].startswith("Saved windows can't be read yet: Waiting for this account's")
        app.page.keyboard.press("Escape")
        app.disk.locked = False
        app.page.click(".plugin-header-btn")
        assert _texts(app, ".browser-win-head") == ["Aclosed×", "c.comclosed×"]
