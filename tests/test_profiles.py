"""Profiles: windows, logins and history of their own, kept over a restart. An app that doesn't know
them (`browser_runtime_info` names no such feature) shows none. Run on tests/fake_app.py."""

from __future__ import annotations

import re

from fake_app import HOME, MAIN, ducky

NEW_APP = {"browser_runtime_info": {"ok": True, "features": ["profiles", "extensions"]}, "browser_pane_logins": {"ok": True}}
WORK = {"id": "work01", "name": "Work", "color": "#5b9dff"}
WORK_TAB = f"{MAIN}~uwork01abcde"
SAVED = {"profiles": {"v": 1, "main": {"name": "Personal", "color": "#f5c451"}, "added": [WORK]}}
SAID = "([type, params]) => askBoot(type, params).then((d) => d, (err) => ({ error: err.message }))"


def _ask(app, type_: str, tab: str = MAIN, **params) -> dict:
    """What a Browser page hears when it asks ui/boot.js."""
    return app.tab(tab).evaluate(SAID, [type_, {"tab": tab, **params}])


def _load(app, tab: str = MAIN) -> dict:
    return _ask(app, "load", tab)


def _window(url: str, at: int = 1) -> dict:
    return {"tabs": [{"id": "p0", "url": url, "title": url.split("//")[1].split(".")[0].upper()}], "active": "p0", "at": at}


def _urls(app, key: str) -> list[str]:
    return [r["url"] for r in app.saved(key).get("rows", [])]


def _hear(app, tab: str = MAIN) -> None:
    """Keep what ui/boot.js tells that page from now on in `window.heard`."""
    app.tab(tab).evaluate("""() => { window.heard = [];
        addEventListener("message", (e) => { if (e.data.type === "profiles") window.heard.push(e.data); }); }""")


def test_a_new_browser_has_one_profile() -> None:
    with ducky(api=NEW_APP) as app:
        app.wait_strip(["*UEFNDUCKY"])
        got = _load(app)
        assert got["profile"]["id"] == "" and got["profile"]["name"] == "Personal"
        assert re.fullmatch(r"#[0-9a-f]{6}", got["profile"]["color"])
        assert got["profiles"] == [got["profile"]] and got["features"] == ["profiles", "extensions", "private"]
        assert len(app.asked("browser_runtime_info")) == 1  # once per start, however often a page loads


def test_a_profile_is_added_and_renamed_and_every_page_hears_of_it() -> None:
    with ducky(api=NEW_APP) as app:
        app.wait_strip(["*UEFNDUCKY"])
        _load(app)
        _hear(app)
        made = _ask(app, "profile", op="add")["profile"]
        assert re.fullmatch(r"[a-z0-9]{6}", made["id"]) and made["name"] == "Profile 2"
        second = _ask(app, "profile", op="add")["profile"]
        assert second["name"] == "Profile 3" and second["color"] != made["color"]

        changed = _ask(app, "profile", op="change", profileId=made["id"], name="  Work ")["profile"]
        assert changed == {"id": made["id"], "name": "Work", "color": made["color"]}
        main = _ask(app, "profile", op="change", profileId="", color="#123456")["profile"]
        assert main == {"id": "", "name": "Personal", "color": "#123456"}

        app.tab().wait_for_function("window.heard.length === 4")
        last = app.tab().evaluate("window.heard[3]")
        assert last["profile"] == main and last["profiles"] == [main, changed, second]
        saved = app.saved("profiles")
        assert saved["added"] == [changed, second] and saved["main"] == {"name": "Personal", "color": "#123456"}

        app.restart()
        app.wait_strip(["*UEFNDUCKY"])
        assert _load(app)["profiles"] == [main, changed, second]


def test_a_change_names_a_profile_that_is_there() -> None:
    with ducky(api=NEW_APP, saved=SAVED) as app:
        app.wait_strip(["*UEFNDUCKY"])
        assert _ask(app, "profile", op="change", name="X")["error"] == "The page didn't say which profile."
        assert _ask(app, "profile", op="change", profileId="gone00", name="X")["error"] == "This profile was removed."
        assert _ask(app, "profile", op="open", profileId="gone00")["error"] == "This profile was removed."
        assert app.saved("profiles")["added"] == [WORK]


def test_two_profiles_keep_their_windows_and_history_apart_over_a_restart() -> None:
    with ducky(api=NEW_APP, saved=SAVED, tabs=(MAIN, WORK_TAB)) as app:
        app.wait_strip(["*UEFNDUCKY"])
        app.wait_strip(["*UEFNDUCKY"], WORK_TAB)
        app.go("a.com")
        app.go("b.com", WORK_TAB)
        app.wait_saved(lambda: "https://a.com" in _urls(app, "history") and "https://b.com" in _urls(app, "history-work01"))
        app.wait_saved(lambda: "a.com" in str(app.saved("windows")) and "b.com" in str(app.saved("windows")))
        assert "https://b.com" not in _urls(app, "history") and "https://a.com" not in _urls(app, "history-work01")

        app.restart()
        app.wait_strip(["*A"])
        app.wait_strip(["*B"], WORK_TAB)
        assert _load(app)["profile"]["name"] == "Personal" and _load(app, WORK_TAB)["profile"] == WORK
        assert [r["url"] for r in _ask(app, "history", WORK_TAB)["rows"]] == ["https://b.com", HOME]

        # Clearing one leaves the other.
        assert _ask(app, "clear-history", WORK_TAB)["ok"] is True
        assert _urls(app, "history-work01") == [] and "https://a.com" in _urls(app, "history")


def test_opening_a_profile_takes_its_open_window_then_its_saved_one_then_a_new_one() -> None:
    saved = SAVED | {"windows": {"v": 1, "windows": {WORK_TAB: _window("https://b.com")}}}
    with ducky(api=NEW_APP, saved=saved) as app:
        app.wait_strip(["*UEFNDUCKY"])
        assert _ask(app, "profile", op="open", profileId="work01")["profile"] == WORK
        app.wait_strip(["*B"], WORK_TAB)
        assert app.page.evaluate("window.__opened") == [WORK_TAB]

        _ask(app, "profile", op="open", profileId="work01")
        assert app.page.evaluate("[window.__opened.length, window.__activated]") == [1, [WORK_TAB]]
        _ask(app, "profile", WORK_TAB, op="open", profileId="")
        assert app.page.evaluate("window.__activated") == [WORK_TAB, MAIN]

        made = _ask(app, "profile", op="add", name="School")["profile"]
        _ask(app, "profile", op="open", profileId=made["id"])
        new = app.page.evaluate("window.__opened")[-1]
        assert re.fullmatch(re.escape(f"{MAIN}~u{made['id']}") + "[a-z0-9]{5}", new)
        app.wait_strip(["*UEFNDUCKY"], new)
        assert _load(app, new)["profile"] == made


def test_the_globe_says_whose_window_it_is_and_opens_one_for_each_profile() -> None:
    saved = SAVED | {"windows": {"v": 1, "windows": {WORK_TAB: _window("https://b.com"), MAIN: _window("https://a.com")}}}
    with ducky(api=NEW_APP, saved=saved) as app:
        app.wait_strip(["*A"])
        page = app.page
        page.click(".plugin-header-btn")
        page.wait_for_selector(".browser-win-menu")
        chips = "els => els.map(e => [e.textContent, e.style.getPropertyValue('--profile')])"
        assert page.eval_on_selector_all(".browser-win-head .browser-win-profile", chips) == [
            ["Personal", "#f5c451"], ["Work", "#5b9dff"]]
        rows = "els => els.map(e => [e.dataset.profile, e.querySelector('.browser-win-label').textContent])"
        assert page.eval_on_selector_all(".browser-win-new", rows) == [["", "+ New window"], ["work01", "+ New window"]]
        page.click('.browser-win-new[data-profile="work01"]')
        assert page.evaluate("window.__opened")[0].startswith(f"{MAIN}~uwork01")


def test_a_page_from_outside_opens_in_the_main_profile() -> None:
    with ducky(api=NEW_APP, saved=SAVED, tabs=(WORK_TAB, MAIN)) as app:
        app.wait_strip(["*UEFNDUCKY"], WORK_TAB)
        app.wait_strip(["*UEFNDUCKY"])
        app.page.evaluate("window.__duckyBrowserPlugin.openAddress('https://a.com')")
        app.wait_strip(["UEFNDUCKY", "*A"])
        assert app.strip(WORK_TAB) == ["*UEFNDUCKY"]


def test_a_profile_goes_only_after_the_person_said_yes() -> None:
    other = f"{MAIN}~uwork01zzzzz"
    saved = SAVED | {
        "windows": {"v": 1, "windows": {
            MAIN: _window("https://a.com"), WORK_TAB: _window("https://b.com"), other: _window("https://c.com")}},
        "history-work01": {"v": 1, "rows": [{"url": "https://b.com", "title": "B", "at": 1}]},
    }
    with ducky(api=NEW_APP, saved=saved, tabs=(MAIN, WORK_TAB)) as app:
        app.wait_strip(["*A"])
        app.wait_strip(["*B"], WORK_TAB)
        _load(app)
        app.page.evaluate("window.__apiAnswers.browser_pane_logins = { ok: false, error: 'cancelled' }")
        assert _ask(app, "profile", op="remove", profileId="work01")["error"] == "cancelled"
        assert app.saved("profiles")["added"] == [WORK] and WORK_TAB in app.disk.tabs["main"]
        assert _urls(app, "history-work01") == ["https://b.com"]

        app.page.evaluate("window.__apiAnswers.browser_pane_logins = { ok: true }")
        assert _ask(app, "profile", op="remove", profileId="work01")["profile"] == WORK
        assert app.asked("browser_pane_logins")[-1] == ["profile_remove", '{"profile":"work01"}']
        assert app.disk.tabs["main"] == [MAIN]
        assert app.saved("profiles")["added"] == [] and _urls(app, "history-work01") == []
        assert list(app.saved("windows")["windows"]) == [MAIN]
        app.page.wait_for_timeout(2600)  # nothing of it is saved again
        assert list(app.saved("windows")["windows"]) == [MAIN] and _urls(app, "history-work01") == []


def test_the_first_profile_cannot_be_removed() -> None:
    with ducky(api=NEW_APP, saved=SAVED) as app:
        app.wait_strip(["*UEFNDUCKY"])
        assert _ask(app, "profile", op="remove", profileId="")["error"] == "The first profile can't be removed."
        assert not [c for c in app.asked("browser_pane_logins") if c[0] == "profile_remove"]


def test_a_window_left_over_from_a_removed_profile_closes() -> None:
    with ducky(api=NEW_APP, tabs=(MAIN, WORK_TAB)) as app:  # the app opens its editor tabs again
        app.wait_strip(["*UEFNDUCKY"])
        app.wait_saved(lambda: app.disk.tabs["main"] == [MAIN], "closing the left-over window")


def test_a_second_ducky_window_follows() -> None:
    with ducky(api=NEW_APP, saved=SAVED) as app:
        app.wait_strip(["*UEFNDUCKY"])
        other = app.another(WORK_TAB)
        other.wait_strip(["*UEFNDUCKY"], WORK_TAB)
        _ask(app, "profile", op="remove", profileId="work01")
        app.wait_saved(lambda: app.disk.tabs["second"] == [], "closing the profile's window there")


def test_todays_app_has_no_profiles() -> None:
    saved = SAVED | {"windows": {"v": 1, "windows": {WORK_TAB: _window("https://b.com"), MAIN: _window("https://a.com")}}}
    with ducky(saved=saved, api={"browser_runtime_info": {"ok": True, "engine": "x"}}) as app:
        app.wait_strip(["*A"])
        got = _load(app)
        assert got["profiles"] == [] and got["features"] == [] and got["profile"]["id"] == ""
        assert _ask(app, "profile", op="add")["error"] == "This version of Ducky has no profiles."
        app.page.click(".plugin-header-btn")
        app.page.wait_for_selector(".browser-win-menu")
        # The other profile's window would open with the main one's logins: it isn't offered.
        assert app.page.eval_on_selector_all(".browser-win-head", "els => els.map(e => e.textContent)") == ["Aopen"]
        assert app.page.eval_on_selector_all(".browser-win-new", "els => els.map(e => e.textContent)") == ["+ New browser window"]
        assert app.saved("profiles") == SAVED["profiles"] and WORK_TAB in app.saved("windows")["windows"]


def test_an_app_that_cannot_answer_still_brings_the_pages_back() -> None:
    with ducky(saved={"windows": {"v": 1, "windows": {MAIN: _window("https://a.com")}}}) as app:  # the call is refused
        app.wait_strip(["*A"])
        assert _load(app)["features"] == []
