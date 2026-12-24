"""The header button's list of Browser windows (ui/boot.js), run in Edge inside a stand-in for Ducky's window."""

from __future__ import annotations

import re

from fake_app import MAIN, ducky

PRIVATE = re.compile(rf"^{re.escape(MAIN)}~private[a-z0-9]{{5}}$")
ASK = "msg => parent.postMessage(Object.assign({channel: 'browser-plugin-boot'}, msg), '*')"
LATER = "const now = Date.now; Date.now = () => now() + 61000"  # a minute on, for this script's clock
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


def test_an_older_app_is_offered_no_private_window() -> None:
    """It would keep that window's logins with all the others."""
    with ducky(saved=SAVED, tabs=()) as app:  # an app without browser_pane_logins
        app.page.click(".plugin-header-btn")
        assert _texts(app, ".browser-win-new, .browser-win-private") == ["+ New browser window"]


def test_a_private_window_opens_beside_the_others_and_leaves_nothing_behind() -> None:
    with ducky(saved=SAVED, tabs=(OPEN,), api={"browser_pane_logins": {"ok": True}}) as app:
        app.wait_strip(["*A", "B"], OPEN)
        page = app.page
        page.click(".plugin-header-btn")
        assert _texts(app, ".browser-win-new, .browser-win-private") == ["+ New browser window", "+ New private window"]

        page.click(".browser-win-private")
        private = page.evaluate("window.__opened")[-1]
        assert PRIVATE.match(private) and _menu_closed(app)
        app.wait_strip(["*UEFNDUCKY"], private)
        app.go("a.com", private)
        app.wait_strip(["*A"], private)
        page.wait_for_timeout(2600)  # past the pauses before a save
        assert private not in app.saved("windows").get("windows", {})
        assert app.disk.saves.count("history") == 0

        # Listed while it is open, by its own name, and never among the closed ones.
        page.click(".plugin-header-btn")
        assert _texts(app, ".browser-win-head") == ["Private windowopen", "A2 tabs", "c.comclosed×"]
        page.keyboard.press("Escape")
        page.click(f'[data-tab-id="{private}"] .editor-tab-close-btn')
        page.click(".plugin-header-btn")
        assert _texts(app, ".browser-win-head") == ["A2 tabs", "c.comclosed×"]
        assert private not in app.saved("windows").get("windows", {})


# Keeps the sections a page is told to show; in place before the page's own scripts run.
HEAR = """window.sections = []; window.addEventListener("message", (e) => {
    if (e.data && e.data.type === "open-settings") window.sections.push(e.data.section); });"""


def _told(app, tab: str, want: list[str]) -> None:
    app.tab(tab).wait_for_function("want => JSON.stringify(window.sections) === JSON.stringify(want)", arg=want)


def test_settings_come_up_in_the_window_that_asks_or_the_newest_never_a_private_one() -> None:
    private = f"{MAIN}~private1"
    with ducky(saved=SAVED, tabs=(private, OPEN)) as app:
        app.context.add_init_script(HEAR)
        app.restart()
        app.wait_strip(["*UEFNDUCKY"], private)
        app.wait_strip(["*A", "B"], OPEN)
        app.wait_scripts()
        page = app.page
        page.evaluate("() => { window.__duckyBrowserPlugin.openSettings('logins'); }")
        _told(app, OPEN, ["logins"])
        page.evaluate("window.dispatchEvent(new CustomEvent('ducky:browser-settings', { detail: { section: 'history' } }))")
        _told(app, OPEN, ["logins", "history"])
        app.tab(private).evaluate(ASK, {"type": "settings", "tab": private})
        _told(app, OPEN, ["logins", "history", ""])
        assert page.evaluate("window.__activated") == [OPEN] * 3
        assert app.tab(private).evaluate("window.sections") == []


def test_settings_with_no_window_open_open_one_first() -> None:
    with ducky(tabs=()) as app:
        app.context.add_init_script(HEAR)
        app.restart()
        app.wait_scripts()
        app.page.evaluate("() => { window.__duckyBrowserPlugin.openSettings('privacy'); }")
        _told(app, MAIN, ["privacy"])
        assert app.page.evaluate("window.__opened") == [MAIN]
    with ducky(saved=SAVED, tabs=()) as app:  # the newest saved window comes back for it
        app.context.add_init_script(HEAR)
        app.restart()
        app.wait_scripts()
        app.page.evaluate("() => { window.__duckyBrowserPlugin.openSettings('privacy'); }")
        _told(app, OPEN, ["privacy"])
        assert app.page.evaluate("window.__opened") == [OPEN]


APP_ASK = """([tab, name, args]) => askBoot("app", { tab, name, args })
    .then((d) => d.result, (err) => err.message)"""
REFUSED = "The Browser's pages may not ask for that."


def test_a_page_reaches_only_the_app_methods_on_the_list() -> None:
    api = {"browser_pane_logins": {"ok": True, "mode": "keep"}, "browser_sites_list": {"sites": ["a.com"]}, "delete_all": {"ok": True}}
    with ducky(api=api) as app:
        app.wait_strip(["*UEFNDUCKY"])
        started = len(app.asked("browser_pane_logins"))

        def ask(name, *args):
            return app.tab().evaluate(APP_ASK, [MAIN, name, list(args)])

        assert ask("browser_pane_logins", "state") == {"ok": True, "mode": "keep"}
        assert ask("browser_sites_list") == {"sites": ["a.com"]}
        assert ask("delete_all") == REFUSED and app.asked("delete_all") == []
        # A profile is removed by its own message, which tidies up here too.
        assert ask("browser_pane_logins", "profile_remove", '{"profile": "work01"}') == REFUSED
        assert ask("browser_pane_logins") == REFUSED
        assert app.asked("browser_pane_logins")[started:] == [["state"]]
        assert ask("browser_site_remove", "a.com") == "method not allowed"  # what the app itself refuses


def test_extensions_and_clearing_mean_the_profile_of_the_window_that_asks() -> None:
    work = f"{MAIN}~uwork01abcde"
    people = {"profiles": {"v": 1, "added": [{"id": "work01", "name": "Work", "color": "#5b9dff"}]}}
    answers = {"browser_pane_logins": {"ok": True}, "browser_clear_browsing_data": {"ok": True}}
    new = answers | {"browser_runtime_info": {"features": ["profiles", "extensions"]}}
    with ducky(api=new, saved=people, tabs=(MAIN, work)) as app:
        app.wait_strip(["*UEFNDUCKY"], work)
        app.wait_strip(["*UEFNDUCKY"])
        for tab in (work, MAIN):
            app.tab(tab).evaluate(APP_ASK, [tab, "browser_pane_logins", ["extension_set", '{"profile":"other1","id":"x","on":true}']])
            app.tab(tab).evaluate(APP_ASK, [tab, "browser_clear_browsing_data", ["cache", "other1"]])
        assert [c for c in app.asked("browser_pane_logins") if c[0] == "extension_set"] == [
            ["extension_set", '{"profile":"work01","id":"x","on":true}'], ["extension_set", '{"profile":"","id":"x","on":true}']]
        assert app.asked("browser_clear_browsing_data") == [["cache", "work01"], ["cache", ""]]
    with ducky(api=answers) as app:  # today's app takes the kind alone
        app.wait_strip(["*UEFNDUCKY"])
        app.tab().evaluate(APP_ASK, [MAIN, "browser_clear_browsing_data", ["cache", ""]])
        assert app.asked("browser_clear_browsing_data") == [["cache"]]


def test_a_page_can_ask_for_a_private_window_and_for_the_settings() -> None:
    said = "(type) => askBoot(type).then(() => 'done', (err) => err.message)"
    with ducky(api={"browser_pane_logins": {"ok": True}}) as app:
        app.wait_strip(["*UEFNDUCKY"])
        app.wait_scripts()
        page = app.page
        app.tab().evaluate(ASK, {"type": "private-window"})
        page.wait_for_function("window.__opened.length === 1")
        assert PRIVATE.match(page.evaluate("window.__opened")[0])

        # Each is answered: a page that waits for it shows an error after a while.
        assert app.tab().evaluate(said, "private-window") == "done"
        assert app.tab().evaluate(said, "settings") == "done"
    with ducky() as app:  # an app whose "private" window would show the person's logins
        app.wait_strip(["*UEFNDUCKY"])
        assert app.tab().evaluate(said, "private-window") == "This version of Ducky has no private windows."
        assert app.page.evaluate("window.__opened") == []


def test_a_page_from_the_history_opens_in_a_window_that_is_open_never_a_private_one() -> None:
    private, other = f"{MAIN}~private1", f"{MAIN}~open1"
    with ducky(tabs=(private, other)) as app:
        app.wait_strip(["*UEFNDUCKY"], private)
        app.wait_strip(["*UEFNDUCKY"], other)
        app.page.evaluate("window.__duckyBrowserPlugin.openAddress('https://a.com')")
        app.wait_strip(["UEFNDUCKY", "*A"], other)
        assert app.strip(private) == ["*UEFNDUCKY"]


def _hover_globe(app) -> None:
    app.page.mouse.move(1200, 600)  # beside the Browser's frame: into it, headless Edge says nothing of leaving
    app.page.hover(".plugin-header-btn")


def test_the_pointer_on_the_globe_warms_the_browser_once_a_minute() -> None:
    with ducky(api={"browser_pane_command": {"ok": True, "warm": True}}) as app:
        app.wait_strip(["*UEFNDUCKY"])
        page = app.page
        _hover_globe(app)
        _hover_globe(app)
        page.click(".plugin-header-btn")
        page.wait_for_selector(".browser-win-menu")
        page.wait_for_timeout(200)
        assert app.asked("browser_pane_command") == [["", "warm"]]

        page.keyboard.press("Escape")
        page.evaluate(LATER)
        _hover_globe(app)
        page.wait_for_function("window.__api.filter(c => c[0] === 'browser_pane_command').length === 2")
        assert app.asked("browser_pane_command") == [["", "warm"], ["", "warm"]]


def test_an_app_that_does_not_know_warm_is_not_asked_again() -> None:
    with ducky(api={"browser_pane_command": {"ok": False, "error": "pane not open"}}) as app:  # 1.2.552's answer
        app.wait_strip(["*UEFNDUCKY"])
        page = app.page
        _hover_globe(app)
        page.wait_for_function("window.__api.some(c => c[0] === 'browser_pane_command')")
        page.evaluate(LATER)
        _hover_globe(app)
        page.click(".plugin-header-btn")
        page.wait_for_selector(".browser-win-menu")
        page.wait_for_timeout(200)
        assert app.asked("browser_pane_command") == [["", "warm"]]
