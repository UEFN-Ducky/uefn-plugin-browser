"""The settings that say how website logins are kept, and which sites agents may use."""

from __future__ import annotations

import time
from datetime import datetime, timedelta

import pytest

from fake_app import ducky

SIGNED_IN = {"ok": True, "account": "me", "others": False, "vault": "none", "why": "", "hello": "", "kept": True}
NO_HELLO = "Windows Hello isn't set up on this PC."


def _mount(app) -> None:
    """The settings window draws the sections into a box of its own."""
    app.page.wait_for_function("() => window.__duckyBrowserPlugin && window.__duckyBrowserPlugin.loginSections")
    app.page.evaluate("""() => {
      window.__said = [];
      const box = document.createElement('div');
      box.id = 'mnt';
      document.body.append(box);
      window.__ls = window.__duckyBrowserPlugin.loginSections(box, (t) => window.__said.push(t));
    }""")
    app.page.wait_for_function("() => [...document.querySelectorAll('#mnt section')].every(s => s.dataset.ready)")


def _text(app, part: str) -> str:
    return app.page.inner_text(f'#mnt [data-part="{part}"]')


def _wait_text(app, part: str, want: str, present: bool = True) -> None:
    for _ in range(100):
        if (want in _text(app, part)) == present:
            return
        app.page.wait_for_timeout(50)
    raise AssertionError(f"{want!r} {'never came' if present else 'stayed'}: {_text(app, part)!r}")


def _answer(app, name: str, value) -> None:
    app.page.evaluate("([n, v]) => { window.__apiAnswers[n] = v; }", [name, value])


def _radio(value: str) -> str:
    return f'#mnt input[type=radio][value="{value}"]'


def _changes(app) -> dict:
    return app.page.evaluate("() => window.__ls.changes()")


def _parts(app) -> list[str]:
    """The sections a person sees."""
    return app.page.evaluate("() => [...document.querySelectorAll('#mnt section')].filter(s => !s.hidden).map(s => s.dataset.part)")


@pytest.mark.parametrize("saved, state, lines, absent", [
    ({}, SIGNED_IN, ["Kept on this PC, for the Ducky account you're signed in to"], ["Lock now"]),
    ({}, SIGNED_IN | {"account": ""}, ["Kept on this PC"], ["for the Ducky account", "Sign in to Ducky"]),
    ({}, SIGNED_IN | {"account": "", "others": True},
     ["Kept on this PC", "Sign in to Ducky to get your website logins back."], []),
    ({"logins": "lock"}, SIGNED_IN | {"vault": "locked"}, ["Locked with Windows Hello"], ["Lock now"]),
    ({"logins": "lock"}, SIGNED_IN | {"vault": "open"}, ["Unlocked until Ducky closes", "Lock now"], []),
    ({"logins": "lock"}, SIGNED_IN | {"vault": "gone", "why": "Windows Hello was reset on this PC."},
     ["Windows Hello was reset on this PC."], ["Lock now"]),
    ({"logins": "private"}, SIGNED_IN, ["Private: nothing is kept", "Also delete the logins kept so far?"],
     ["Stay signed in on sites that forget me"]),
    ({}, {"ok": False, "error": "the browser isn't running"},
     ["Ducky can't tell how your logins are kept: the browser isn't running"], []),
])
def test_the_line_says_what_is_true_now(saved, state, lines, absent) -> None:
    with ducky(prefs=saved, tabs=(), api={"browser_pane_logins": state}) as app:
        _mount(app)
        text = _text(app, "logins")
        for line in lines:
            assert line in text
        for line in absent:
            assert line not in text
        assert app.page.is_checked(_radio(saved.get("logins", "keep")))
        assert "a program running as you could read this data" in text
        assert "A change counts for pages you open from now on." in text
        assert app.asked("browser_pane_logins") == [["state"]]
        assert _changes(app) == {}


def test_the_lock_is_grey_with_the_reason_when_hello_cant_be_used() -> None:
    with ducky(tabs=(), api={"browser_pane_logins": SIGNED_IN | {"hello": NO_HELLO}}) as app:
        _mount(app)
        assert app.page.is_disabled(_radio("lock"))
        assert not app.page.is_disabled(_radio("keep")) and not app.page.is_disabled(_radio("private"))
        assert NO_HELLO in _text(app, "logins")


@pytest.mark.parametrize("refusal, words", [
    ({"ok": False, "error": "cancelled", "vault": "none"}, "Windows Hello was cancelled"),
    ({"ok": False, "error": "no key could be made", "vault": "none"}, "no key could be made"),
])
def test_a_refused_setup_puts_the_old_choice_back(refusal, words) -> None:
    with ducky(tabs=(), api={"browser_pane_logins": SIGNED_IN}) as app:
        _mount(app)
        _answer(app, "browser_pane_logins", refusal)
        app.page.click(_radio("lock"))  # not `check`: it wants the choice to stay
        _wait_text(app, "logins", words)
        assert app.page.is_checked(_radio("keep")) and not app.page.is_checked(_radio("lock"))
        assert not app.page.is_disabled(_radio("lock"))
        assert app.asked("browser_pane_logins") == [["state"], ["setup"]]
        assert words in app.page.evaluate("window.__said")[0]
        assert _changes(app) == {}


def test_the_lock_counts_once_hello_made_its_key() -> None:
    with ducky(tabs=(), api={"browser_pane_logins": SIGNED_IN}) as app:
        _mount(app)
        _answer(app, "browser_pane_logins", {"ok": True})
        app.page.check(_radio("lock"))
        app.page.wait_for_function("() => window.__api.some(c => c[1] === 'setup')"
                                   " && !document.querySelector('#mnt input[value=keep]').disabled")
        assert app.page.is_checked(_radio("lock"))
        assert _changes(app) == {"logins": "lock"}


def test_no_second_hello_prompt_while_the_key_is_there() -> None:
    with ducky(tabs=(), api={"browser_pane_logins": SIGNED_IN | {"vault": "open"}}) as app:
        _mount(app)
        app.page.check(_radio("lock"))
        assert app.page.is_checked(_radio("lock"))
        assert app.asked("browser_pane_logins") == [["state"]]
        assert _changes(app) == {"logins": "lock"}


def test_private_without_deleting_keeps_what_is_kept() -> None:
    with ducky(tabs=(), api={"browser_pane_logins": SIGNED_IN}) as app:
        _mount(app)
        assert "Also delete the logins kept so far?" not in _text(app, "logins")
        app.page.check(_radio("private"))
        text = _text(app, "logins")
        assert "Also delete the logins kept so far?" in text
        assert "Stay signed in on sites that forget me" not in text
        assert _changes(app) == {"logins": "private"}
        assert app.asked("browser_pane_logins") == [["state"]]


def test_private_and_deleting_forgets_them_once_on_save() -> None:
    with ducky(tabs=(), api={"browser_pane_logins": SIGNED_IN}) as app:
        _mount(app)
        app.page.check(_radio("private"))
        app.page.check('#mnt label:has-text("Also delete the logins kept so far?") input')
        assert app.asked("browser_pane_logins") == [["state"]]
        assert _changes(app) == {"logins": "private"}
        assert _changes(app) == {"logins": "private"}
        assert app.asked("browser_pane_logins") == [["state"], ["forget"]]


def test_a_box_ticked_then_keep_again_deletes_nothing() -> None:
    with ducky(tabs=(), api={"browser_pane_logins": SIGNED_IN}) as app:
        _mount(app)
        app.page.check(_radio("private"))
        app.page.check('#mnt label:has-text("Also delete the logins kept so far?") input')
        app.page.check(_radio("keep"))
        assert _changes(app) == {}
        assert app.asked("browser_pane_logins") == [["state"]]


@pytest.mark.parametrize("saved, want", [({}, {"keepSession": False}), ({"keepSession": False}, {"keepSession": True})])
def test_changes_hold_only_what_changed(saved, want) -> None:
    with ducky(prefs=saved, tabs=(), api={"browser_pane_logins": SIGNED_IN}) as app:
        _mount(app)
        box = '#mnt label:has-text("Stay signed in on sites that forget me") input'
        assert app.page.is_checked(box) == (saved.get("keepSession") is not False)
        assert "Not for banks and account pages." in _text(app, "logins")
        assert _changes(app) == {}
        app.page.click(box)
        assert _changes(app) == want
        app.page.click(box)
        assert _changes(app) == {}


def test_lock_now_locks_and_says_so() -> None:
    with ducky(prefs={"logins": "lock"}, tabs=(), api={"browser_pane_logins": SIGNED_IN | {"vault": "open"}}) as app:
        _mount(app)
        _answer(app, "browser_pane_logins", SIGNED_IN | {"vault": "locked"})
        app.page.click('#mnt button:has-text("Lock now")')
        _wait_text(app, "logins", "Locked with Windows Hello")
        assert "Lock now" not in _text(app, "logins")
        assert app.asked("browser_pane_logins") == [["state"], ["lock"], ["state"]]


def test_a_lock_without_its_key_says_so_and_can_be_set_up_again() -> None:
    why = "Your logins aren't locked when Ducky closes: their Windows Hello key is missing. Set up the lock again."
    with ducky(prefs={"logins": "lock"}, tabs=(), api={"browser_pane_logins": SIGNED_IN | {"vault": "none", "why": why}}) as app:
        _mount(app)
        assert why in _text(app, "logins") and "Lock now" not in _text(app, "logins")
        _answer(app, "browser_pane_logins", SIGNED_IN | {"vault": "open"})
        app.page.click('#mnt button:has-text("Set up the lock again")')
        _wait_text(app, "logins", "Unlocked until Ducky closes")
        assert "Set up the lock again" not in _text(app, "logins")
        assert app.asked("browser_pane_logins") == [["state"], ["setup"], ["state"]]


def test_an_app_without_logins_shows_no_logins_section() -> None:
    with ducky(tabs=()) as app:
        _mount(app)
        assert _parts(app) == []
        assert _changes(app) == {}
        app.page.evaluate("() => window.__ls.unmount()")
        assert app.asked("browser_pane_logins") == [["state"]]  # asked once; the app doesn't have it


def test_unmount_takes_the_sections_away() -> None:
    with ducky(tabs=(), api={"browser_pane_logins": SIGNED_IN}) as app:
        _mount(app)
        assert _parts(app) == ["logins"]
        app.page.evaluate("() => window.__ls.unmount()")
        assert _parts(app) == []


DEC_23 = datetime(2026, 12, 23, 12).timestamp()  # seconds, local time: the page shows local days
SITES = {"ok": True, "all_until": 0, "pending": [],
         "sites": [{"host": "x.com", "at": DEC_23, "chat": "c1"}, {"host": "github.com", "at": DEC_23, "chat": "c2"}]}


def _sites_app(**api):
    return ducky(tabs=(), api={"browser_sites_list": SITES, "browser_site_remove": {"ok": True}} | api)


def _remove(app, label: str) -> None:
    app.page.click(f'#mnt .browser-settings-site:has-text("{label}") button:has-text("Remove")')


def test_the_sites_agents_may_use() -> None:
    with _sites_app() as app:
        _mount(app)
        assert _parts(app) == ["sites"]
        rows = app.page.eval_on_selector_all("#mnt .browser-settings-site", "els => els.map(e => "
                                             "[e.querySelector('span').textContent, e.querySelector('button').textContent])")
        assert rows == [["x.com, allowed Dec 23", "Remove"], ["github.com, allowed Dec 23", "Remove"]]
        text = _text(app, "sites")
        assert "Never: banks, payment and account pages." in text
        assert "No sites yet" not in text and "Every site" not in text
        assert app.asked("browser_sites_list") == [[]]
        assert _changes(app) == {}


def test_no_sites_yet() -> None:
    with _sites_app(browser_sites_list={"ok": True, "all_until": 0, "sites": [], "pending": []}) as app:
        _mount(app)
        text = _text(app, "sites")
        assert "No sites yet. An agent asks you in the chat first." in text
        assert "Never: banks, payment and account pages." in text


def test_removing_one_site() -> None:
    with _sites_app() as app:
        _mount(app)
        _answer(app, "browser_sites_list", SITES | {"sites": SITES["sites"][1:]})
        _remove(app, "x.com")
        _wait_text(app, "sites", "x.com", present=False)
        assert "github.com, allowed Dec 23" in _text(app, "sites")
        assert app.asked("browser_site_remove") == [["x.com"]]
        assert app.asked("browser_sites_list") == [[], []]


def test_a_refused_remove_keeps_the_row_and_says_why() -> None:
    with _sites_app(browser_site_remove={"ok": False, "error": "Ducky is busy"}) as app:
        _mount(app)
        _remove(app, "x.com")
        app.page.wait_for_function("() => window.__said.length")
        assert "Ducky is busy" in app.page.evaluate("window.__said")[0]
        assert "x.com, allowed Dec 23" in _text(app, "sites")
        assert not app.page.is_disabled('#mnt .browser-settings-site:has-text("x.com") button')


def test_every_site_until_tomorrow_with_remove() -> None:
    until = (datetime.now() + timedelta(days=1)).replace(hour=14, minute=5, second=0, microsecond=0).timestamp()
    with _sites_app(browser_sites_list=SITES | {"all_until": until, "sites": []}) as app:
        _mount(app)
        text = _text(app, "sites")
        assert "Every site, until 14:05 tomorrow" in text
        assert "No sites yet" not in text
        _answer(app, "browser_sites_list", SITES | {"sites": []})
        _remove(app, "Every site")
        _wait_text(app, "sites", "No sites yet. An agent asks you in the chat first.")
        assert app.asked("browser_site_remove") == [["*"]]


def test_every_site_that_ran_out_is_not_shown() -> None:
    with _sites_app(browser_sites_list=SITES | {"all_until": time.time() - 60, "sites": []}) as app:
        _mount(app)
        text = _text(app, "sites")
        assert "Every site" not in text
        assert "No sites yet. An agent asks you in the chat first." in text


def test_both_sections_on_a_new_app() -> None:
    with _sites_app(browser_pane_logins=SIGNED_IN) as app:
        _mount(app)
        assert _parts(app) == ["logins", "sites"]


def test_an_older_app_without_the_sites_list_leaves_it_out() -> None:
    with ducky(tabs=(), api={"browser_pane_logins": SIGNED_IN}) as app:
        _mount(app)
        assert _parts(app) == ["logins"]
        assert "Agents may use" not in app.page.inner_text("#mnt")
