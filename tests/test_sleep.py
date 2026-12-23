"""Pages nobody looked at for a while give their memory back and keep their place in the strip.
The time is handed to sleepCheck(now), so no test waits an hour. Run on tests/fake_app.py."""

from __future__ import annotations

import pytest

from fake_app import MAIN, ducky

YES = {"browser.command": {"ok": True, "sleep": True}}
MIN = 60 * 1000
HOUR = 60 * MIN


def _two(app, tab: str = MAIN) -> None:
    """A on one page tab, then B on a new one: A is off screen."""
    app.go("a.com", tab)
    app.wait_strip(["*A"], tab)
    app.tab(tab).click("#newtab")
    app.go("b.com", tab)
    app.wait_strip(["A", "*B"], tab)
    _settled(app, tab)


def _settled(app, tab: str = MAIN) -> None:
    for _ in range(100):
        if app.tab(tab).evaluate("tabs.every((t) => !t.loading)"):
            return
        app.page.wait_for_timeout(50)
    raise AssertionError("a page never finished loading")


def _check(app, later_ms: int = 0, tab: str = MAIN) -> None:
    """One round of the minute timer, `later_ms` from now."""
    app.tab(tab).evaluate(f"sleepCheck(Date.now() + {later_ms})")


def _asleep(app, tab: str = MAIN) -> list[str]:
    return app.tab(tab).evaluate("tabs.filter((t) => t.asleep).map((t) => t.url)")


def _asked(app) -> int:
    return sum(1 for c in app.calls("browser.command") if c.get("command") == "can_sleep")


def _closed(app, tab: str = MAIN) -> list[str]:
    ids = dict(app.tab(tab).evaluate("tabs.map((t) => [t.id, t.url])"))
    return [ids.get(c["tab"], c["tab"]) for c in app.calls("browser.close", tab)]


def test_a_page_unused_for_an_hour_lets_go_and_keeps_its_name() -> None:
    with ducky(answers=YES) as app:
        _two(app)
        _check(app)
        _check(app, 59 * MIN)
        assert _asleep(app) == []
        _check(app, 61 * MIN)
        assert _asleep(app) == ["https://a.com"]
        assert _closed(app) == ["https://a.com"]
        assert app.strip() == ["A", "*B"]
        assert app.tab().evaluate("tabs[0].loading") is False


def test_a_click_opens_the_same_address_again() -> None:
    with ducky(answers=YES) as app:
        _two(app)
        _check(app)
        _check(app, 2 * HOUR)
        app.tab().click('.ptab:has-text("A")')
        app.wait_strip(["*A", "B"])
        assert app.loaded()[-1] == "https://a.com"
        assert _asleep(app) == []


def test_the_saved_window_still_has_the_sleeping_page() -> None:
    with ducky(answers=YES) as app:
        _two(app)
        _check(app)
        _check(app, 2 * HOUR)
        assert _asleep(app) == ["https://a.com"]
        def saved() -> list[tuple[str, str]]:
            window = app.saved("windows").get("windows", {}).get(MAIN, {})
            return [(t["url"], t["title"]) for t in window.get("tabs", [])]

        both = [("https://a.com", "A"), ("https://b.com", "B")]
        app.wait_saved(lambda: saved() == both, "the window with both pages")
        app.page.wait_for_timeout(1500)  # nor does a later save leave it out
        assert saved() == both


@pytest.mark.parametrize(("hours", "slept_at", "kept_at"), [(4, 4 * HOUR + MIN, 3 * HOUR), (0, 0, 48 * HOUR)])
def test_the_setting_says_how_long(hours: int, slept_at: int, kept_at: int) -> None:
    with ducky(prefs={"sleepAfter": hours}, answers=YES) as app:
        _two(app)
        _check(app)
        _check(app, kept_at)
        assert _asleep(app) == []
        if slept_at:
            _check(app, slept_at)
            assert _asleep(app) == ["https://a.com"]
        assert _asked(app) == (1 if slept_at else 0)


def test_beyond_twelve_loaded_pages_the_longest_unused_go_at_once() -> None:
    with ducky(answers=YES) as app:
        app.wait_strip(["*UEFNDUCKY"])
        app.tab().evaluate("for (let i = 0; i < 13; i++) openTab('https://n' + i + '.com')")
        _settled(app)
        _check(app)
        assert _asleep(app) == ["https://uefnducky.org", "https://n0.com"]
        assert app.tab().evaluate("tabs.filter((t) => !t.asleep).length") == 12


def test_the_page_on_screen_never_sleeps() -> None:
    with ducky(answers=YES) as app:
        _two(app)
        _check(app)
        _check(app, 30 * HOUR)
        assert _asleep(app) == ["https://a.com"]  # B stays, however long it is shown


@pytest.mark.parametrize("mark", ["popup", "loading"])
def test_a_popup_or_a_loading_page_is_left_alone(mark: str) -> None:
    with ducky(answers=YES) as app:
        _two(app)
        _check(app)
        app.tab().evaluate(f"tabs[0].{mark} = true")
        _check(app, 2 * HOUR)
        assert _asleep(app) == [] and _asked(app) == 0


def test_a_private_windows_pages_never_sleep() -> None:
    private = f"{MAIN}~private1"
    with ducky(tabs=(private,), answers=YES) as app:
        _two(app, private)
        _check(app, tab=private)
        _check(app, 2 * HOUR, private)
        assert _asleep(app, private) == [] and _asked(app) == 0


@pytest.mark.parametrize("answer", [
    {"ok": True, "sleep": False, "why": "it plays sound"},
    {"ok": False, "error": "unknown command"},  # an app from before can_sleep
])
def test_a_page_that_says_no_is_asked_again_after_ten_minutes(answer: dict) -> None:
    with ducky(answers={"browser.command": answer}) as app:
        _two(app)
        _check(app)
        _check(app, 61 * MIN)
        assert _asleep(app) == [] and _asked(app) == 1
        _check(app, 65 * MIN)
        assert _asked(app) == 1
        app.page.evaluate("window.__answers['browser.command'] = {ok: true, sleep: true}")
        _check(app, 72 * MIN)
        assert _asked(app) == 2 and _asleep(app) == ["https://a.com"]


def test_a_page_shown_while_the_app_was_asking_stays() -> None:
    with ducky(answers=YES) as app:
        _two(app)
        _check(app)
        app.tab().evaluate(f"""(() => {{ const round = sleepCheck(Date.now() + {2 * HOUR});
                                       activateTab(tabs[0].id); return round; }})()""")
        assert _asleep(app) == [] and _closed(app) == []
