"""The added profiles of before 1.0.58: their windows and history come to the others once, their logins
stay on this PC until the person deletes them. Run on tests/fake_app.py."""

from __future__ import annotations

import re

from fake_app import MAIN, ducky

NEW_APP = {"browser_runtime_info": {"ok": True, "features": ["profiles", "extensions"]}, "browser_pane_logins": {"ok": True}}
WORK = {"id": "work01", "name": "Profile 2", "color": "#5b9dff"}
WORK_TAB = f"{MAIN}~uwork01abcde"
PROFILES = {"v": 1, "main": {"name": "Personal", "color": "#f5c451"}, "added": [WORK]}
NORMAL = re.compile(rf"{re.escape(MAIN)}~[a-z0-9]{{6}}")
SAID = "([type, params]) => askBoot(type, params).then((d) => d, (err) => ({ error: err.message }))"
ROW = '[data-part="old-logins"] .sp-row'


def _window(*urls: str, at: int = 1) -> dict:
    tabs = [{"id": f"p{i}", "url": url, "title": url.split("//")[1].split(".")[0].upper()} for i, url in enumerate(urls)]
    return {"tabs": tabs, "active": "p0", "at": at}


def _saved(**more) -> dict:
    return {
        "profiles": PROFILES,
        "windows": {"v": 1, "windows": {MAIN: _window("https://a.com", at=5),
                                        WORK_TAB: _window("https://b.com", "https://c.com", "https://d.com")}},
        "history": {"v": 1, "rows": [{"url": "https://a.com", "title": "A", "at": 30}, {"url": "https://both.com", "title": "Mine", "at": 10}]},
        "history-work01": {"v": 1, "rows": [{"url": "https://b.com", "title": "B", "at": 20},
                                            {"url": "https://both.com", "title": "Theirs", "at": 5}]},
    } | more


def _ask(app, type_: str, **params) -> dict:
    """What a Browser page hears when it asks ui/boot.js."""
    return app.tab().evaluate(SAID, [type_, params])


def _windows(app) -> dict[str, list[str]]:
    return {tab: [t["url"] for t in w["tabs"]] for tab, w in app.saved("windows").get("windows", {}).items()}


def _wait_moved(app) -> None:
    app.wait_saved(lambda: app.saved("profiles").get("moved") is True, "the step")


def _heads(app) -> list[str]:
    app.page.click(".plugin-header-btn")
    app.page.wait_for_selector(".browser-win-menu")
    return app.page.eval_on_selector_all(".browser-win-head", "els => els.map(e => e.textContent)")


def test_a_window_of_an_old_profile_comes_back_as_a_closed_one_like_the_others() -> None:
    with ducky(api=NEW_APP, saved=_saved()) as app:
        app.wait_strip(["*A"])
        _wait_moved(app)
        now = _windows(app)
        assert now.pop(MAIN) == ["https://a.com"]
        [(tab, urls)] = now.items()
        assert NORMAL.fullmatch(tab) and urls == ["https://b.com", "https://c.com", "https://d.com"]

        assert _heads(app) == ["Aopen", "B3 tabs, closed×"]
        assert app.page.query_selector(".browser-win-profile") is None
        app.page.click(".browser-win-head:has-text('closed')")
        app.wait_strip(["*B", "C", "D"], tab)


def test_the_history_of_an_old_profile_joins_the_one_there_is() -> None:
    with ducky(api=NEW_APP, saved=_saved()) as app:
        _wait_moved(app)
        rows = [(r["url"], r["title"]) for r in app.saved("history")["rows"]]
        assert rows == [("https://a.com", "A"), ("https://b.com", "B"), ("https://both.com", "Mine")]
        assert app.saved("history-work01")["rows"] == []
        assert [r["url"] for r in _ask(app, "history")["rows"]] == ["https://a.com", "https://b.com", "https://both.com"]


def test_the_step_runs_once_also_with_two_ducky_windows() -> None:
    with ducky(api=NEW_APP, saved=_saved(), slow=60) as app:
        other = app.another(f"{MAIN}~other1")
        app.wait_strip(["*A"])
        other.wait_strip(["*UEFNDUCKY"], f"{MAIN}~other1")
        _wait_moved(app)
        app.page.wait_for_timeout(1500)
        assert sum(urls[:1] == ["https://b.com"] for urls in _windows(app).values()) == 1

        app.disk.saves.clear()
        app.restart()
        app.wait_strip(["*A"])
        app.page.wait_for_timeout(800)
        assert "profiles" not in app.disk.saves and "history" not in app.disk.saves
        assert sum(urls[:1] == ["https://b.com"] for urls in _windows(app).values()) == 1


def test_locked_data_only_puts_the_step_off() -> None:
    with ducky(api=NEW_APP, saved=_saved(), locked=True) as app:
        app.wait_strip(["*UEFNDUCKY"])
        assert WORK_TAB in _windows(app) and "moved" not in app.saved("profiles")
        app.disk.locked = False
        _wait_moved(app)
        assert WORK_TAB not in _windows(app)


def test_an_open_window_of_an_old_profile_closes_and_waits_in_the_list() -> None:
    """The app opens its editor tabs again after a restart, under their old ids."""
    with ducky(api=NEW_APP, saved=_saved(), tabs=(MAIN, WORK_TAB)) as app:
        app.wait_strip(["*A"])
        app.wait_saved(lambda: app.disk.tabs["main"] == [MAIN], "closing the old window")
        assert _heads(app) == ["Aopen", "B3 tabs, closed×"]
        app.page.wait_for_timeout(1500)
        assert WORK_TAB not in _windows(app) and app.loaded(WORK_TAB) == []


def test_moved_windows_are_never_the_ones_dropped_from_a_long_list() -> None:
    many = {f"{MAIN}~old{i}": _window(f"https://n{i}.com", at=100 + i) for i in range(20)}
    with ducky(api=NEW_APP, saved=_saved(windows={"v": 1, "windows": many | {WORK_TAB: _window("https://b.com")}})) as app:
        app.wait_strip(["*UEFNDUCKY"])
        _wait_moved(app)
        app.go("a.com")
        app.wait_saved(lambda: _windows(app).get(MAIN) == ["https://a.com"])
        assert ["https://b.com"] in _windows(app).values()
        assert any(head.startswith("B") for head in _heads(app))


def test_nothing_is_written_for_someone_who_never_had_a_profile() -> None:
    with ducky(api=NEW_APP) as app:
        app.wait_strip(["*UEFNDUCKY"])
        app.page.wait_for_timeout(800)
        assert app.saved("profiles") == {} and "profiles" not in app.disk.saves
        assert _ask(app, "profile", op="add").get("error")  # nobody makes one any more


def test_pages_hear_nothing_of_profiles() -> None:
    with ducky(api=NEW_APP, saved=_saved()) as app:
        app.wait_strip(["*A"])
        app.tab().wait_for_function("features.includes('extensions') && features.includes('private')")
        assert app.tab().evaluate("features.includes('profiles')") is False
        assert set(_ask(app, "load")) == {"channel", "id", "ok", "window"}
        assert len(app.asked("browser_runtime_info")) == 1  # once per start, however often a page loads


def _privacy(app):
    tab = app.tab()
    app.wait_strip(["*A"])
    _wait_moved(app)
    tab.evaluate("openSettings('privacy')")
    return tab


def test_the_logins_of_an_old_profile_stay_until_they_are_deleted() -> None:
    with ducky(api=NEW_APP, saved=_saved()) as app:
        tab = _privacy(app)
        tab.wait_for_selector(ROW)
        assert tab.inner_text(f"{ROW} span") == "Logins of an old profile (Profile 2)"

        app.page.evaluate("window.__apiAnswers.browser_pane_logins = { ok: false, error: 'cancelled' }")
        tab.click(f"{ROW} button")
        tab.wait_for_function("document.querySelector('.sp-say').textContent === 'Nothing was deleted.'")
        assert app.saved("profiles")["added"] == [WORK] and tab.is_enabled(f"{ROW} button")

        app.page.evaluate("window.__apiAnswers.browser_pane_logins = { ok: true }")
        tab.click(f"{ROW} button")
        tab.wait_for_selector(ROW, state="detached")
        assert app.asked("browser_pane_logins")[-1] == ["profile_remove", '{"profile":"work01"}']
        assert app.saved("profiles")["added"] == []
        assert ["https://b.com", "https://c.com", "https://d.com"] in _windows(app).values()  # its tabs stay


def test_without_an_old_profile_there_is_no_row() -> None:
    old_app = {"browser_runtime_info": {"ok": True, "engine": "x"}, "browser_pane_logins": {"ok": True}}
    for api, saved in ((NEW_APP, {}), (old_app, {"profiles": PROFILES})):  # nothing there; an app that can't delete it
        with ducky(api=api, saved=saved) as app:
            app.wait_strip(["*UEFNDUCKY"])
            tab = app.tab()
            tab.evaluate("openSettings('privacy')")
            tab.wait_for_selector('[data-part="data"]')
            app.page.wait_for_timeout(400)
            assert tab.query_selector(ROW) is None


def test_the_old_address_of_the_profiles_leads_to_the_logins() -> None:
    with ducky(api=NEW_APP) as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab = app.tab()
        tab.evaluate("openTab('ducky://settings/profiles')")
        tab.wait_for_selector("#sp-logins")
        assert tab.query_selector('#settings-page nav [data-section="profiles"]') is None


def test_a_page_from_outside_opens_in_an_open_window() -> None:
    with ducky(api=NEW_APP) as app:
        app.wait_strip(["*UEFNDUCKY"])
        app.page.evaluate("window.__duckyBrowserPlugin.openAddress('https://a.com')")
        app.wait_strip(["UEFNDUCKY", "*A"])
