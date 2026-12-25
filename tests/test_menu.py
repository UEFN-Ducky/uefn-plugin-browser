"""The menu at the right end of the Browser's toolbar (ui/menu.js). Run on tests/fake_app.py."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from fake_app import MAIN, ducky

UI = Path(__file__).resolve().parents[1] / "ui"
NEW_APP = {"browser_runtime_info": {"ok": True, "features": ["extensions"]}, "browser_pane_logins": {"ok": True}}
PRIVATE = f"{MAIN}~private1"
PICTURE = "data:image/gif;base64,R0lGODlhAQABAAAAACw="
SAM = {"ok": True, "signed_in": True, "name": "Sam Doe", "email": "sam@example.com", "picture": PICTURE}
NOBODY = {"ok": True, "signed_in": False}
DONE = "?continue=https%3A%2F%2Fmyaccount.google.com%2F"
SIGN_IN = "https://accounts.google.com/ServiceLogin" + DONE
GOOGLE = {
    "Switch account": "https://accounts.google.com/AccountChooser" + DONE,
    "Add another account": "https://accounts.google.com/AddSession" + DONE,
    "Manage your Google Account": "https://myaccount.google.com/",
    "Sign out": "https://accounts.google.com/Logout",
}
OLDER = [*list(GOOGLE)[:3], "Sign out of Google"]
REST = ["Block ads here", "New tab", "New private window", "History", "Downloads", "Extensions", "Clear browsing data", "Settings"]
MENU = "#ducky-menu:not(.is-closing)"
ITEM = f"{MENU} [role^=menuitem]"
FOCUSED = "document.activeElement.dataset.row"
RELOADS = "window.__calls.filter(c => c.params && c.params.command === 'reload').length"


def _start(app, tab: str = MAIN, account: dict | None = None):
    """The Browser page once it is up, noting which pages and settings it opens. ``account``: what
    the app says of the Google account; None is an app that can't tell."""
    app.wait_strip(["*UEFNDUCKY"], tab)
    frame = app.tab(tab)
    # In braces: Playwright calls a function that an expression gives back.
    frame.evaluate("""() => { window.went = [];
        window.openTab = (url) => { window.went.push(url); };
        window.openDownloads = () => { window.went.push("downloads"); };
        window.openSettings = (section = "") => { window.went.push("settings:" + section); }; }""")
    _account(frame, account or {"ok": False, "error": "unknown action: 'google'"})
    return frame


def _account(frame, answer: dict) -> None:
    frame.wait_for_function("!accountAsking")
    frame.evaluate("async (answer) => { window.askApp = async () => answer; await refreshAccount(); }", answer)


def _window(frame, **window) -> None:
    frame.evaluate("w => window.postMessage({channel: 'uefn-plugin-ui', event: {type: 'panel.window', ...w}}, '*')", window)


def _rows(frame) -> list[str]:
    return frame.eval_on_selector_all(ITEM, "els => els.map(e => e.querySelector('.dm-name').textContent)")


def _open(frame) -> list[str]:
    frame.click("#menu")
    frame.wait_for_selector(MENU)
    return _rows(frame)


def _press(frame, text: str) -> None:
    frame.click(f'{ITEM}:has(.dm-name:text-is("{text}"))')


def _closed(frame) -> None:
    frame.wait_for_selector("#ducky-menu", state="detached")


def test_signed_in_it_starts_with_the_account_and_each_row_has_an_icon() -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app, account=SAM)
        assert _open(frame) == [*GOOGLE, *REST]
        assert frame.text_content(".dm-who strong") == "Sam Doe" and frame.text_content(".dm-who span") == "sam@example.com"
        assert frame.get_attribute(".dm-account img", "src") == PICTURE
        icons = frame.eval_on_selector_all(ITEM, "els => els.map(e => e.querySelectorAll('svg.line-icon > *').length > 0"
                                                 " && e.querySelector('svg').getAttribute('width') === '16')")
        assert icons == [True] * len(icons)
        assert "profile" not in frame.evaluate("document.getElementById('ducky-menu').outerHTML").lower()
        assert frame.get_attribute("#menu", "aria-expanded") == "true"
        frame.click("#menu")  # a second press closes it
        _closed(frame)
        assert frame.get_attribute("#menu", "aria-expanded") == "false"


def test_signed_out_it_offers_to_sign_in() -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app, account=NOBODY)
        assert _open(frame) == ["Sign in to Google", *REST]
        assert frame.query_selector(".dm-account") is None
        _press(frame, "Sign in to Google")
        _closed(frame)
        assert frame.evaluate("window.went") == [SIGN_IN]


def test_an_app_that_cannot_tell_who_it_is_keeps_the_four_ways_to_google() -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app)
        assert _open(frame) == [*OLDER, *REST]
        assert frame.text_content("#ducky-menu h3") == "Google account"
        assert frame.query_selector(".dm-account") is None


def test_the_open_menu_and_its_button_follow_the_account() -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app, account=NOBODY)
        assert frame.query_selector("#menu svg.line-icon") and frame.text_content("#menu") == ""
        _open(frame)
        frame.press(ITEM, "End")
        _account(frame, SAM)
        assert _rows(frame) == [*GOOGLE, *REST]
        assert frame.evaluate(FOCUSED) == "Settings"  # the person stays on their row
        assert frame.get_attribute("#menu img", "src") == PICTURE
        assert frame.get_attribute("#menu", "title") == "Menu, Sam Doe"
        # A picture from the web is never fetched here, and no letter takes its place.
        _account(frame, {**SAM, "picture": "https://lh3.googleusercontent.com/a"})
        assert frame.query_selector("#menu img") is None and frame.query_selector("#menu svg.line-icon")
        assert frame.text_content("#menu") == ""


def test_a_press_counts_while_the_app_says_who_it_is() -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app, account=SAM)
        frame.hover("#menu")
        app.page.mouse.down()
        frame.evaluate("paintButtons()")
        app.page.mouse.up()
        frame.wait_for_selector(MENU)


def test_rows_that_open_a_page_or_the_settings() -> None:
    settings = {"History": "history", "Extensions": "extensions", "Clear browsing data": "privacy", "Settings": ""}
    with ducky(api=NEW_APP) as app:
        frame = _start(app, account=SAM)
        for text in [*GOOGLE, *settings, "New tab", "Downloads"]:
            _open(frame)
            _press(frame, text)
            _closed(frame)
        assert frame.evaluate("window.went") == [*GOOGLE.values(), *(f"settings:{s}" for s in settings.values()),
                                                 "https://uefnducky.org", "downloads"]


def test_the_blockers_switch_keeps_the_menu_open() -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app, account=SAM)
        pane = f"{MAIN}::{app.calls('browser.open')[0]['tab']}"

        def state(**more) -> None:
            app.push({"type": "browser_pane_state", "pane_id": pane, "url": "https://shop.com/", "title": "S", "ready": True, **more})

        row = f"{MENU} [data-shield]"
        state(shield="basic", blocked=7)
        app.wait_strip(["*S"])
        _open(frame)
        assert frame.get_attribute(row, "aria-checked") == "true" and frame.text_content(f"{row} .dm-side") == "7"
        frame.evaluate("sel => { document.querySelector(sel).mine = true; }", row)
        state(shield="basic", blocked=8)
        frame.wait_for_function("sel => document.querySelector(sel).querySelector('.dm-side').textContent === '8'", arg=row)
        assert frame.evaluate("sel => document.querySelector(sel).mine", row) is True  # a press in between is not lost

        frame.click(row)
        assert frame.get_attribute(row, "aria-checked") == "false" and frame.text_content(f"{row} .dm-side") == ""
        app.page.wait_for_function(f"{RELOADS} === 1")
        app.wait_saved(lambda: app.saved("shield").get("off") == ["shop.com"])
        assert frame.is_visible(MENU)


def test_an_app_without_the_blocker_has_no_switch() -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app, account=SAM)
        frame.evaluate("paintShield({})")
        assert _open(frame) == [*GOOGLE, *REST[1:]]


def test_zen_is_offered_only_where_the_app_has_it() -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app, account=SAM)
        _window(frame, focus=False, zen=False)  # the main window has none
        frame.wait_for_function("hostZen")
        assert "Zen mode" not in _open(frame)
        frame.press("body", "Escape")
        _closed(frame)
        _window(frame, focus=True, zen=False)
        frame.wait_for_function("canZen()")
        rows = _open(frame)
        assert rows[rows.index("New private window") + 1] == "Zen mode"
        assert frame.text_content(f'{ITEM}[data-row="Zen mode"] .dm-side') == "F11"
        _press(frame, "Zen mode")
        _closed(frame)
        assert app.calls("window.zen") == [{"on": True}]
        _window(frame, focus=True, zen=True)
        frame.wait_for_function("panelWindow.zen")
        frame.press("body", "F11")
        app.page.wait_for_function("window.__calls.filter(c => c.method === 'window.zen').length === 2")
        assert app.calls("window.zen")[-1] == {"on": False}


def test_a_private_window_opens() -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app)
        _open(frame)
        _press(frame, "New private window")
        _closed(frame)
        assert app.page.evaluate("window.__opened")[-1].startswith(f"{MAIN}~private")


def test_an_error_is_said_in_the_menu() -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app)
        frame.evaluate("() => { window.askBoot = async () => { throw new Error('no room for a window'); }; }")
        _open(frame)
        _press(frame, "New private window")
        frame.wait_for_selector("#ducky-menu .dm-error:not(:empty)")
        assert frame.text_content("#ducky-menu .dm-error") == "no room for a window"
        frame.evaluate("() => { window.askBoot = async () => ({}); }")
        _press(frame, "New private window")  # and it can be tried again
        _closed(frame)


def test_the_keyboard_moves_presses_and_closes() -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app, account=SAM)
        _open(frame)
        press = app.page.keyboard.press
        assert frame.evaluate(FOCUSED) == "Switch account"
        for key, row in (("ArrowUp", "Settings"), ("ArrowDown", "Switch account"), ("ArrowDown", "Add another account"),
                         ("End", "Settings"), ("Home", "Switch account")):
            press(key)
            assert frame.evaluate(FOCUSED) == row, key
        press("Escape")
        _closed(frame)
        assert frame.evaluate("document.activeElement.id") == "menu"
        press("Enter")
        frame.wait_for_selector(MENU)
        press("End")
        press("Enter")
        _closed(frame)
        assert frame.evaluate("window.went") == ["settings:"]


def test_an_app_without_private_windows_or_extensions_offers_neither() -> None:
    with ducky() as app:  # it refuses `browser_pane_logins`: such a window would show the person's logins
        assert _open(_start(app)) == [*OLDER, *(r for r in REST if r not in ("New private window", "Extensions"))]


def test_a_private_window_shows_nothing_of_the_person() -> None:
    with ducky(api=NEW_APP, tabs=(PRIVATE,)) as app:
        frame = _start(app, PRIVATE, SAM)
        assert _open(frame) == ["Block ads here", "New tab", "New private window", "Downloads", "Settings"]
        assert frame.query_selector(".dm-account") is None and frame.query_selector("#menu img") is None


@pytest.mark.parametrize("size", [(900, 620), (240, 220), (400, 150)])
def test_the_menu_stays_inside_the_panel(size: tuple[int, int]) -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app, account=SAM)
        app.page.evaluate("([w, h]) => { document.querySelector('iframe').style.cssText = `width:${w}px;height:${h}px;border:0`; }",
                          list(size))
        frame.wait_for_function("([w, h]) => innerWidth === w && innerHeight === h", arg=list(size))
        frame.evaluate("() => document.getElementById('menu').click()")
        frame.wait_for_selector("#ducky-menu", state="attached")
        app.page.wait_for_timeout(300)  # grown
        box = frame.evaluate("""() => { const m = document.getElementById("ducky-menu"), a = document.getElementById("app");
            const r = m.getBoundingClientRect(), p = a.getBoundingClientRect();
            return { inside: r.left >= p.left && r.right <= p.right && r.top >= p.top && r.bottom <= p.bottom,
                     seen: r.height, scrolls: m.scrollHeight > m.clientHeight }; }""")
        assert box["inside"] and box["seen"] > 40
        assert box["scrolls"] or size[1] > 600


# ── How it opens and what it wears ──


def test_the_page_gets_the_hole_at_full_size_and_keeps_it_until_the_menu_is_gone() -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app, account=SAM)
        app.page.wait_for_timeout(400)
        # Slow enough to look at: the page's own timer still ends it.
        frame.add_style_tag(content=".menu-pop { animation-duration: 5s !important; }")
        app.page.evaluate("window.__calls.length = 0")
        _open(frame)
        app.page.wait_for_function("window.__calls.some(c => c.method === 'browser.bounds' && c.params.holes.length)")
        full = frame.evaluate("(({ width, height }) => [width, height])(boxOf(document.getElementById('ducky-menu')))")
        holes = [b["holes"] for b in app.calls("browser.bounds")]
        assert [[[h["width"], h["height"]] for h in cut] for cut in holes] == [[full]] * len(holes)
        assert frame.evaluate("document.getElementById('ducky-menu').getBoundingClientRect().width") < full[0]

        during = frame.evaluate("() => { hideOver(); const el = document.getElementById('ducky-menu');"
                                " return [el.className.includes('is-closing'), el.inert, popupHoles().length]; }")
        assert during == [True, True, 1]
        _closed(frame)
        assert frame.evaluate("popupHoles().length") == 0
        app.page.wait_for_timeout(100)
        assert app.calls("browser.bounds")[-1]["holes"] == []


def test_a_press_while_it_closes_opens_it_again() -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app, account=SAM)
        _open(frame)
        frame.evaluate("() => { hideOver(); els.menu.click(); }")
        assert frame.evaluate("document.querySelectorAll('#ducky-menu').length") == 1
        app.page.wait_for_timeout(300)
        assert frame.is_visible(MENU)


def test_reduced_motion_opens_and_closes_at_once() -> None:
    with ducky(api=NEW_APP) as app:
        app.page.emulate_media(reduced_motion="reduce")
        frame = _start(app, account=SAM)
        _open(frame)
        assert frame.evaluate("getComputedStyle(document.getElementById('ducky-menu')).animationName") == "none"
        assert frame.evaluate("() => { hideOver(); return document.getElementById('ducky-menu'); }") is None


def test_it_wears_the_apps_colours() -> None:
    with ducky(api=NEW_APP) as app:
        frame = _start(app, account=SAM)
        frame.evaluate("""() => { const s = document.documentElement.style;
            s.setProperty("--dropdown-bg", "rgb(250, 250, 250)"); s.setProperty("--text", "rgb(20, 20, 20)"); }""")
        _open(frame)
        look = frame.evaluate("(({ backgroundColor, color }) => [backgroundColor, color])(getComputedStyle(document.getElementById('ducky-menu')))")
        assert look == ["rgb(250, 250, 250)", "rgb(20, 20, 20)"]


@pytest.mark.parametrize("name", ["index.html", "menu.js", "icons.js", "place.js", "shield.js"])
def test_no_colour_of_its_own(name: str) -> None:
    text = (UI / name).read_text("utf-8")
    fixed = re.findall(r"(?<![\w&])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![\w-])|\b(?:rgb|hsl)a?\(\s*[\d.]+", text)
    assert fixed == []
    assert name != "index.html" or '<script src="../../_kit/ducky.js"></script>' in text
