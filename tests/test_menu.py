"""The menu at the right end of the Browser's toolbar (ui/menu.js). Run on tests/fake_app.py."""

from __future__ import annotations

import re

import pytest

from fake_app import MAIN, ducky

NEW_APP = {"browser_runtime_info": {"ok": True, "features": ["profiles", "extensions"]}, "browser_pane_logins": {"ok": True}}
WORK = {"id": "work01", "name": "Work", "color": "#5b9dff"}
SAVED = {"profiles": {"v": 1, "main": {"name": "Personal", "color": "#f5c451"}, "added": [WORK]}}
PRIVATE = f"{MAIN}~private1"
GOOGLE = {
    "Switch account": "https://accounts.google.com/AccountChooser?continue=https%3A%2F%2Fwww.google.com%2F",
    "Add another account": "https://accounts.google.com/AddSession?continue=https%3A%2F%2Fwww.google.com%2F",
    "Manage your Google Account": "https://myaccount.google.com/",
    "Sign out of Google": "https://accounts.google.com/Logout",
}
REST = ["New private window", "History", "Extensions", "Clear browsing data", "Settings"]
ITEM = "#ducky-menu [role=menuitem]"
FOCUSED = "document.activeElement.textContent"


def _start(app, tab: str = MAIN):
    """The Browser page once it is up, noting which pages and settings it opens."""
    app.wait_strip(["*UEFNDUCKY"], tab)
    frame = app.tab(tab)
    # In braces: Playwright calls a function that an expression gives back.
    frame.evaluate("""() => { window.went = [];
        window.openTab = (url) => { window.went.push(url); };
        window.openSettings = (section = "") => { window.went.push("settings:" + section); }; }""")
    return frame


def _open(frame) -> list[str]:
    """Open the menu: its rows, without the letter in a profile's circle."""
    frame.click("#menu")
    frame.wait_for_selector("#ducky-menu")
    return frame.eval_on_selector_all(ITEM, "els => els.map(e => e.querySelector('.dm-name').textContent)")


def _press(frame, text: str) -> None:
    frame.click(f'{ITEM}:has(.dm-name:text-is("{text}"))')


def _closed(frame) -> None:
    frame.wait_for_selector("#ducky-menu", state="detached")


def test_the_menu_lists_profiles_google_and_the_rest() -> None:
    with ducky(api=NEW_APP, saved=SAVED) as app:
        frame = _start(app)
        assert _open(frame) == ["Work", "Add a profile", "Manage profiles", *GOOGLE, *REST]
        assert frame.text_content(".dm-now .dm-name") == "Personal" and frame.text_content(".dm-now .dm-circle") == "P"
        assert frame.get_attribute("#menu", "aria-expanded") == "true"
        frame.click("#menu")  # a second press closes it
        _closed(frame)
        assert frame.get_attribute("#menu", "aria-expanded") == "false"


def test_rows_that_open_a_page_or_the_settings() -> None:
    settings = {"Manage profiles": "profiles", "History": "history", "Extensions": "extensions",
                "Clear browsing data": "privacy", "Settings": ""}
    with ducky(api=NEW_APP, saved=SAVED) as app:
        frame = _start(app)
        for text in [*GOOGLE, *settings]:
            _open(frame)
            _press(frame, text)
            _closed(frame)
        assert frame.evaluate("window.went") == [*GOOGLE.values(), *(f"settings:{s}" for s in settings.values())]


def test_another_profile_and_a_private_window_open() -> None:
    with ducky(api=NEW_APP, saved=SAVED) as app:
        frame = _start(app)
        _open(frame)
        _press(frame, "Work")
        _closed(frame)
        assert re.fullmatch(re.escape(MAIN) + "~uwork01[a-z0-9]{5}", app.page.evaluate("window.__opened")[-1])
        _open(frame)
        _press(frame, "New private window")
        _closed(frame)
        assert app.page.evaluate("window.__opened")[-1].startswith(f"{MAIN}~private")


def test_add_a_profile_makes_the_next_one_and_opens_it() -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app)
        assert _open(frame)[0] == "Add a profile"
        _press(frame, "Add a profile")
        _closed(frame)
        [made] = app.saved("profiles")["added"]
        assert made["name"] == "Profile 2" and made["color"] != app.saved("profiles")["main"]["color"]
        assert app.page.evaluate("window.__opened")[-1].startswith(f"{MAIN}~u{made['id']}")
        assert _open(frame)[0] == "Profile 2"


def test_an_error_is_said_in_the_menu() -> None:
    with ducky(api=NEW_APP, refusals=True) as app:
        frame = _start(app)
        _open(frame)
        app.disk.refuse = "the disk is full"
        _press(frame, "Add a profile")
        frame.wait_for_selector("#ducky-menu .dm-error:not(:empty)")
        assert frame.text_content("#ducky-menu .dm-error") == "the disk is full"
        app.disk.refuse = ""
        _press(frame, "Add a profile")  # and it can be tried again
        _closed(frame)


def test_the_open_menu_follows_the_profiles() -> None:
    with ducky(api=NEW_APP, saved=SAVED) as app:
        frame = _start(app)
        _open(frame)
        frame.press(ITEM, "End")
        frame.evaluate("""() => { profiles = [...profiles, { id: "home01", name: "Home", color: "#6dcea0" }];
            window.dispatchEvent(new Event("ducky-profiles")); }""")
        names = frame.eval_on_selector_all(ITEM, "els => els.map(e => e.querySelector('.dm-name').textContent)")
        assert names[:2] == ["Work", "Home"]
        assert frame.evaluate(FOCUSED) == "Settings"  # the person stays on their row


def test_the_keyboard_moves_presses_and_closes() -> None:
    with ducky(api=NEW_APP, saved=SAVED) as app:
        frame = _start(app)
        _open(frame)
        press = app.page.keyboard.press
        assert frame.evaluate(FOCUSED) == "WWork"
        for key, row in (("ArrowUp", "Settings"), ("ArrowDown", "WWork"), ("ArrowDown", "Add a profile"),
                         ("End", "Settings"), ("Home", "WWork")):
            press(key)
            assert frame.evaluate(FOCUSED) == row, key
        press("Escape")
        _closed(frame)
        assert frame.evaluate("document.activeElement.id") == "menu"
        press("Enter")
        frame.wait_for_selector("#ducky-menu")
        press("End")
        press("Enter")
        _closed(frame)
        assert frame.evaluate("window.went") == ["settings:"]


def test_todays_app_has_no_profile_rows_and_no_extensions() -> None:
    with ducky(api={"browser_pane_logins": {"ok": True}}) as app:
        frame = _start(app)
        assert _open(frame) == [*GOOGLE, *(r for r in REST if r != "Extensions")]
        assert frame.query_selector(".dm-now") is None


def test_an_app_without_private_windows_offers_none() -> None:
    with ducky() as app:  # it refuses `browser_pane_logins`: such a window would show the person's logins
        assert _open(_start(app)) == [*GOOGLE, "History", "Clear browsing data", "Settings"]


def test_a_private_window_offers_two_rows() -> None:
    with ducky(api=NEW_APP, saved=SAVED, tabs=(PRIVATE,)) as app:
        frame = _start(app, PRIVATE)
        assert _open(frame) == ["New private window", "Settings"]
        assert frame.query_selector(".dm-now") is None


@pytest.mark.parametrize("size", [(900, 520), (240, 220), (400, 150)])
def test_the_menu_stays_inside_the_panel(size: tuple[int, int]) -> None:
    with ducky(api=NEW_APP, saved=SAVED) as app:
        frame = _start(app)
        app.page.evaluate("([w, h]) => { document.querySelector('iframe').style.cssText = `width:${w}px;height:${h}px;border:0`; }",
                          list(size))
        frame.wait_for_function("([w, h]) => innerWidth === w && innerHeight === h", arg=list(size))
        frame.evaluate("() => document.getElementById('menu').click()")
        frame.wait_for_selector("#ducky-menu", state="attached")
        box = frame.evaluate("""() => { const m = document.getElementById("ducky-menu"), a = document.getElementById("app");
            const r = m.getBoundingClientRect(), p = a.getBoundingClientRect();
            return { inside: r.left >= p.left && r.right <= p.right && r.top >= p.top && r.bottom <= p.bottom,
                     seen: r.height, scrolls: m.scrollHeight > m.clientHeight }; }""")
        assert box["inside"] and box["seen"] > 40
        assert box["scrolls"] or size[1] > 500
