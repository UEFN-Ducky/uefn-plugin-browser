"""History comes back after a restart, one save per page visited, and the prefs hold plain settings
only. Run on tests/fake_app.py, which saves by the app's own rules."""

from __future__ import annotations

import re

from fake_app import HOME, MAIN, ROOT, ducky


def _rows(app) -> list[tuple[str, str]]:
    return [(r["url"], r["title"]) for r in app.saved("history").get("rows", [])]


def _start(app) -> str:
    """The homepage is up and in the history: its native page's id."""
    app.wait_strip(["*UEFNDUCKY"])
    app.wait_saved(lambda: _rows(app) == [(HOME, "UEFNDUCKY")])
    app.page.wait_for_timeout(2100)  # past the pause between two saves
    app.disk.saves.clear()
    return f"{MAIN}::{app.calls('browser.open')[0]['tab']}"


def test_a_page_load_is_one_visit_saved_once() -> None:
    with ducky() as app:
        _start(app)
        app.go("a.com")  # six events, as the launcher sends them
        app.wait_saved(lambda: _rows(app) == [("https://a.com", "A"), (HOME, "UEFNDUCKY")])
        app.page.wait_for_timeout(2500)
        assert app.disk.saves.count("history") == 1


def test_a_title_that_comes_late_updates_the_visit_once() -> None:
    with ducky() as app:
        pane = _start(app)
        for n in range(10):
            app.push({"type": "browser_pane_state", "pane_id": pane, "url": "https://a.com/", "title": f"A {n}",
                      "loading": False, "ready": True})
            app.page.wait_for_timeout(90)
        app.wait_saved(lambda: _rows(app) == [("https://a.com/", "A 9"), (HOME, "UEFNDUCKY")])
        assert app.disk.saves.count("history") == 1


def test_a_page_still_loading_a_private_one_and_ducky_itself_are_no_visits() -> None:
    with ducky() as app:
        pane = _start(app)
        for state in ({"url": "https://redirect.com/", "loading": True}, {"url": "https://bank.com/", "private": True},
                      {"url": "http://localhost:3000/"}, {"url": "http://127.0.0.1:8080/x"}, {"url": "about:blank"}):
            app.push({"type": "browser_pane_state", "pane_id": pane, "title": "x", "loading": False, "ready": True} | state)
        app.page.wait_for_timeout(2500)
        assert app.disk.saves.count("history") == 0 and _rows(app) == [(HOME, "UEFNDUCKY")]


def test_pages_that_come_back_after_a_restart_are_no_new_visits() -> None:
    with ducky() as app:
        app.go("a.com")
        app.wait_saved(lambda: _rows(app)[:1] == [("https://a.com", "A")] and "a.com" in str(app.saved("windows")))
        app.page.wait_for_timeout(700)
        app.disk.saves.clear()
        app.restart()
        app.wait_strip(["*A"])
        app.page.wait_for_timeout(2600)
        assert app.loaded() == ["https://a.com"] and app.disk.saves.count("history") == 0


def test_the_address_bar_suggests_what_was_visited_before_the_restart() -> None:
    with ducky(saved={"history": {"v": 1, "rows": [{"url": "https://old.com/", "title": "Old", "at": 1}]}}) as app:
        app.go("a.com")
        app.wait_saved(lambda: ("https://a.com", "A") in _rows(app))
        app.restart()
        app.wait_strip(["*A"])
        app.tab().fill("#url", "ol")
        app.tab().wait_for_function("[...document.querySelectorAll('.suggest-url')].map(e => e.textContent).join() === 'https://old.com/'")


def _type_and_enter(app, text: str) -> str:
    """Type in the address bar, wait for the list, press Enter: where it goes."""
    tab = app.tab()
    tab.fill("#url", text)
    tab.wait_for_selector(".suggest-item")
    tab.press("#url", "Enter")
    app.page.wait_for_function("window.__calls.some(c => c.method === 'browser.navigate')")
    return app.calls("browser.navigate")[-1]["url"]


def test_a_typed_address_is_not_swapped_for_an_old_page_of_that_site() -> None:
    old = {"history": {"v": 1, "rows": [{"url": "https://news.com/2019/old-story", "title": "Old", "at": 1}]}}
    with ducky(saved=old) as app:
        app.wait_strip(["*UEFNDUCKY"])
        assert _type_and_enter(app, "news.com") == "https://news.com"
    with ducky(saved=old) as app:  # the start of a site's name still completes, and the list shows it
        app.wait_strip(["*UEFNDUCKY"])
        assert _type_and_enter(app, "new") == "https://news.com/2019/old-story"
    with ducky(saved=old) as app:  # words are a search, whatever a title says
        app.wait_strip(["*UEFNDUCKY"])
        assert _type_and_enter(app, "old") == "https://duckduckgo.com/?q=old"


SHARED = "window.__duckyBrowserPlugin"


def test_the_settings_read_and_clear_the_history_through_the_shared_door() -> None:
    with ducky() as app:
        _start(app)
        assert app.page.evaluate(f"{SHARED}.history.read().then(rows => rows.map(r => r.url))") == [HOME]
        app.page.evaluate(f"{SHARED}.history.clear()")
        assert _rows(app) == []
        assert app.page.evaluate(f"{SHARED}.history.read()") == []


def test_a_window_of_its_own_writes_down_what_is_visited_in_it() -> None:
    """The app tells only the window a page is in. Cleared in one window, the history stays cleared in both."""
    own = f"{MAIN}~own111"
    with ducky() as app:
        pane = _start(app)
        other = app.another(own, focus=own)
        other.wait_strip(["*UEFNDUCKY"], own)
        app.page.wait_for_timeout(2500)
        app.disk.saves.clear()
        other.go("a.com", own)
        app.wait_saved(lambda: _rows(app)[:1] == [("https://a.com", "A")])
        app.page.wait_for_timeout(2500)
        assert app.disk.saves.count("history") == 1

        visit = {"type": "browser_pane_state", "url": "https://b.com/", "title": "B", "loading": False, "ready": True}
        app.push(visit | {"pane_id": pane})  # not saved yet
        other.page.evaluate(f"{SHARED}.history.clear()")
        app.page.wait_for_timeout(2500)
        assert _rows(app) == []


def test_a_page_that_moves_to_another_window_is_no_new_visit() -> None:
    own = f"{MAIN}~own111"
    state = {"type": "browser_pane_state", "loading": False, "ready": True}
    with ducky() as app:
        _start(app)
        other = app.another(own, focus=own)
        other.wait_strip(["*UEFNDUCKY"], own)
        app.page.wait_for_timeout(2500)
        app.disk.saves.clear()
        # Out of the main window with its page, which loads nothing.
        other.push(state | {"pane_id": f"{MAIN}~moved1::t1", "url": "https://old.com/", "title": "Old"})
        # A page visited there comes back to the main window.
        other.go("a.com", own)
        app.wait_saved(lambda: _rows(app)[:1] == [("https://a.com", "A")])
        back = f"{own}::{other.calls('browser.open', own)[0]['tab']}"
        app.push(state | {"pane_id": back, "url": "https://a.com", "title": "A"})
        app.page.wait_for_timeout(2500)
        assert app.disk.saves.count("history") == 1 and "https://old.com/" not in str(_rows(app))


def test_history_that_cannot_be_cleared_says_why() -> None:
    with ducky(refusals=True) as app:
        _start(app)
        app.disk.refuse = "the disk is full"
        assert app.page.evaluate(f"{SHARED}.history.clear().then(() => '', err => err.message)") == "the disk is full"
        assert _rows(app) == [(HOME, "UEFNDUCKY")]


def test_a_history_row_opens_its_address_in_a_new_page_tab() -> None:
    with ducky() as app:
        _start(app)
        app.page.evaluate(f"{SHARED}.openAddress('https://a.com/')")
        pushed = app.page.evaluate("window.__pushed.filter(e => e.type === 'browser_pane_new_window')")
        assert pushed == [{"type": "browser_pane_new_window", "pane_id": MAIN, "url": "https://a.com/"}]
        app.wait_saved(lambda: "https://a.com/" in app.loaded(), "the page tab")


def test_pages_of_a_private_window_are_no_visits() -> None:
    with ducky() as app:
        _start(app)
        app.push({"type": "browser_pane_state", "pane_id": f"{MAIN}~privateab12c::t1", "url": "https://bank.com/",
                  "title": "Bank", "loading": False, "ready": True})
        app.page.wait_for_timeout(2500)
        assert app.disk.saves.count("history") == 0 and _rows(app) == [(HOME, "UEFNDUCKY")]


def test_the_old_settings_with_the_last_address_go() -> None:
    with ducky(prefs={"homepage": "https://h.com", "agentSites": "x.com", "lastUrl": "https://private.com/"}) as app:
        app.wait_strip(["*H"])
        app.wait_saved(lambda: app.saved("prefs") == {"homepage": "https://h.com", "agentSites": "x.com"})


def test_changed_settings_reach_the_page_that_is_open() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        app.page.evaluate("window.__duckyPluginHost.forPlugin('browser').prefs.set({homepage: 'https://start.com'})")
        app.wait_saved(lambda: app.saved("prefs").get("homepage") == "https://start.com")
        app.page.wait_for_timeout(200)
        app.tab().click("#newtab")
        app.wait_strip(["UEFNDUCKY", "*START"])


def test_the_prefs_hold_plain_settings_only() -> None:
    """A list or an object there is refused or lost: it goes in a document (ui/boot.js)."""
    page = (ROOT / "ui" / "index.html").read_text(encoding="utf-8")
    assert set(re.findall(r'"prefs\.set", \{ id(?:: "(\w+)")?', page)) == {"homepage", ""}
    assert re.findall(r'"prefs\.set", \{ id,(.*?)\}', page) == [" value: null "]
    # The windows' script keeps no settings of its own: it only drops the ones no longer used.
    boot = (ROOT / "ui" / "boot.js").read_text(encoding="utf-8")
    assert re.findall(r"prefs\.set\((.*?)\)", boot) == ["patch"]


def test_the_old_login_and_debugging_settings_go_once_the_app_no_longer_reads_them() -> None:
    old = {"keepLogins": True, "enableCdp": False, "homepage": "https://h.com"}
    with ducky(prefs=old, api={"browser_pane_logins": {"ok": True}}) as app:
        app.wait_saved(lambda: app.saved("prefs") == {"homepage": "https://h.com"})
    with ducky(prefs=old) as app:  # an app without browser_pane_logins still keeps logins by them
        app.page.wait_for_function("window.__api.some(c => c[0] === 'browser_pane_logins')")
        app.page.wait_for_timeout(200)
        assert app.saved("prefs") == old
