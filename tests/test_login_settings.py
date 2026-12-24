"""The settings that say how website logins are kept, and which sites agents may use."""

from __future__ import annotations

import time
from datetime import datetime, timedelta

import pytest

from fake_app import ducky
from test_settings import settings

SIGNED_IN = {"ok": True, "account": "me", "others": False, "vault": "none", "why": "", "hello": "", "kept": True}
NO_HELLO = "Windows Hello isn't set up on this PC."
SESSION = '.sp-check:has-text("Stay signed in on sites that forget me") input'
DELETE = 'button:has-text("Delete them")'


def _mount(app, section: str):
    """The settings on that section, once the app answered for each part of it. What the Browser asked
    the app at its start is forgotten."""
    app.tab().wait_for_function("() => restored")
    app.page.evaluate("window.__api.length = 0")
    tab = settings(app, section)
    tab.wait_for_function("() => [...document.querySelectorAll('.sp-part')].every(s => s.dataset.ready)")
    return tab


def _text(tab, part: str) -> str:
    return tab.inner_text(f'[data-part="{part}"]')


def _wait_text(tab, part: str, want: str, present: bool = True) -> None:
    for _ in range(100):
        if (want in _text(tab, part)) == present:
            return
        tab.wait_for_timeout(50)
    raise AssertionError(f"{want!r} {'never came' if present else 'stayed'}: {_text(tab, part)!r}")


def _said(tab) -> str:
    return tab.text_content(".sp-say")


def _wait_said(tab, words: str) -> None:
    tab.wait_for_function("(words) => document.querySelector('.sp-say').textContent.includes(words)", arg=words)


def _answer(app, name: str, value) -> None:
    app.page.evaluate("([n, v]) => { window.__apiAnswers[n] = v; }", [name, value])


def _radio(value: str) -> str:
    return f'[data-part="logins"] input[type=radio][value="{value}"]'


def _wait_kept(app, want: dict) -> None:
    app.wait_saved(lambda: app.saved("prefs") == want, f"the settings {want}")


def _parts(tab) -> list[str]:
    """The parts a person sees."""
    return tab.evaluate("() => [...document.querySelectorAll('.sp-part')].filter(s => !s.hidden).map(s => s.dataset.part)")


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
    with ducky(prefs=saved, api={"browser_pane_logins": state}) as app:
        tab = _mount(app, "logins")
        text = _text(tab, "logins")
        for line in lines:
            assert line in text
        for line in absent:
            assert line not in text
        assert tab.is_checked(_radio(saved.get("logins", "keep")))
        assert "a program running as you could read this data" in text
        assert "A change counts for pages you open from now on." in text
        assert app.asked("browser_pane_logins") == [["state"]]
        assert app.calls("prefs.set") == []


def test_the_choices_stand_below_each_other() -> None:
    with ducky(api={"browser_pane_logins": SIGNED_IN}) as app:
        tab = _mount(app, "logins")
        at = tab.eval_on_selector_all('[data-part="logins"] input[type=radio]', "els => els.map(e => e.getBoundingClientRect().toJSON())")
        assert len({r["left"] for r in at}) == 1 and len({r["top"] for r in at}) == 3


def test_the_lock_is_grey_with_the_reason_when_hello_cant_be_used() -> None:
    with ducky(api={"browser_pane_logins": SIGNED_IN | {"hello": NO_HELLO}}) as app:
        tab = _mount(app, "logins")
        assert tab.is_disabled(_radio("lock"))
        assert not tab.is_disabled(_radio("keep")) and not tab.is_disabled(_radio("private"))
        assert NO_HELLO in _text(tab, "logins")


@pytest.mark.parametrize("refusal, words", [
    ({"ok": False, "error": "cancelled", "vault": "none"}, "Windows Hello was cancelled"),
    ({"ok": False, "error": "no key could be made", "vault": "none"}, "no key could be made"),
])
def test_a_refused_setup_puts_the_old_choice_back(refusal, words) -> None:
    with ducky(api={"browser_pane_logins": SIGNED_IN}) as app:
        tab = _mount(app, "logins")
        _answer(app, "browser_pane_logins", refusal)
        tab.click(_radio("lock"))  # not `check`: it wants the choice to stay
        _wait_text(tab, "logins", words)
        _wait_said(tab, words)
        assert tab.is_checked(_radio("keep")) and not tab.is_checked(_radio("lock"))
        assert not tab.is_disabled(_radio("lock"))
        assert app.asked("browser_pane_logins") == [["state"], ["setup"]]
        assert app.calls("prefs.set") == []


def test_the_lock_counts_once_hello_made_its_key() -> None:
    with ducky(api={"browser_pane_logins": SIGNED_IN}) as app:
        tab = _mount(app, "logins")
        _answer(app, "browser_pane_logins", SIGNED_IN | {"vault": "open"})
        tab.check(_radio("lock"))
        _wait_kept(app, {"logins": "lock"})
        _wait_text(tab, "logins", "Unlocked until Ducky closes")
        assert tab.is_checked(_radio("lock"))
        assert app.asked("browser_pane_logins") == [["state"], ["setup"], ["state"]]


def test_no_second_hello_prompt_while_the_key_is_there() -> None:
    with ducky(api={"browser_pane_logins": SIGNED_IN | {"vault": "open"}}) as app:
        tab = _mount(app, "logins")
        tab.check(_radio("lock"))
        _wait_kept(app, {"logins": "lock"})
        assert tab.is_checked(_radio("lock"))
        assert app.asked("browser_pane_logins") == [["state"]]


def test_private_without_deleting_keeps_what_is_kept() -> None:
    with ducky(api={"browser_pane_logins": SIGNED_IN}) as app:
        tab = _mount(app, "logins")
        assert "Also delete the logins kept so far?" not in _text(tab, "logins")
        tab.check(_radio("private"))
        _wait_kept(app, {"logins": "private"})
        _wait_text(tab, "logins", "Also delete the logins kept so far?")
        assert "Private: nothing is kept" in _text(tab, "logins")
        assert "Stay signed in on sites that forget me" not in _text(tab, "logins")
        assert app.asked("browser_pane_logins") == [["state"]]


def test_private_and_deleting_forgets_them_once() -> None:
    with ducky(api={"browser_pane_logins": SIGNED_IN}) as app:
        tab = _mount(app, "logins")
        tab.check(_radio("private"))
        tab.click(DELETE)
        _wait_said(tab, "The logins kept so far were deleted.")
        assert tab.is_disabled(DELETE)
        assert app.asked("browser_pane_logins") == [["state"], ["forget"]]
        assert app.saved("prefs") == {"logins": "private"}


def test_a_refused_delete_says_why_and_can_be_tried_again() -> None:
    with ducky(prefs={"logins": "private"}, api={"browser_pane_logins": SIGNED_IN}) as app:
        tab = _mount(app, "logins")
        _answer(app, "browser_pane_logins", {"ok": False, "error": "a file is in use"})
        tab.click(DELETE)
        _wait_said(tab, "The kept logins couldn't be deleted: a file is in use")
        assert not tab.is_disabled(DELETE)


def test_private_then_keep_again_deletes_nothing() -> None:
    with ducky(api={"browser_pane_logins": SIGNED_IN}) as app:
        tab = _mount(app, "logins")
        tab.check(_radio("private"))
        _wait_kept(app, {"logins": "private"})
        tab.check(_radio("keep"))
        _wait_kept(app, {"logins": "keep"})
        _wait_text(tab, "logins", "Also delete the logins kept so far?", present=False)
        assert app.asked("browser_pane_logins") == [["state"]]


@pytest.mark.parametrize("saved", [{}, {"keepSession": False}])
def test_staying_signed_in_counts_at_once(saved) -> None:
    with ducky(prefs=saved, api={"browser_pane_logins": SIGNED_IN}) as app:
        tab = _mount(app, "logins")
        was = saved.get("keepSession") is not False
        assert tab.is_checked(SESSION) == was
        assert "Not for banks and account pages." in _text(tab, "logins")
        assert app.calls("prefs.set") == []
        tab.click(SESSION)
        _wait_kept(app, {"keepSession": not was})
        tab.click(SESSION)
        _wait_kept(app, {"keepSession": was})


def test_a_choice_that_could_not_be_kept_goes_back() -> None:
    with ducky(api={"browser_pane_logins": SIGNED_IN}) as app:
        tab = _mount(app, "logins")
        app.page.evaluate("() => { const no = Promise.reject(new Error('locked')); no.catch(() => {});"
                          " window.__answers['prefs.set'] = no; }")
        tab.click(_radio("private"))
        _wait_said(tab, "This setting couldn't be saved: locked")
        assert tab.is_checked(_radio("keep"))
        assert "Kept on this PC" in _text(tab, "logins")


def test_lock_now_locks_and_says_so() -> None:
    with ducky(prefs={"logins": "lock"}, api={"browser_pane_logins": SIGNED_IN | {"vault": "open"}}) as app:
        tab = _mount(app, "logins")
        _answer(app, "browser_pane_logins", SIGNED_IN | {"vault": "locked"})
        tab.click('button:has-text("Lock now")')
        _wait_text(tab, "logins", "Locked with Windows Hello")
        assert "Lock now" not in _text(tab, "logins")
        assert app.asked("browser_pane_logins") == [["state"], ["lock"], ["state"]]


def test_a_lock_without_its_key_says_so_and_can_be_set_up_again() -> None:
    why = "Your logins aren't locked when Ducky closes: their Windows Hello key is missing. Set up the lock again."
    with ducky(prefs={"logins": "lock"}, api={"browser_pane_logins": SIGNED_IN | {"vault": "none", "why": why}}) as app:
        tab = _mount(app, "logins")
        assert why in _text(tab, "logins") and "Lock now" not in _text(tab, "logins")
        _answer(app, "browser_pane_logins", SIGNED_IN | {"vault": "open"})
        tab.click('button:has-text("Set up the lock again")')
        _wait_text(tab, "logins", "Unlocked until Ducky closes")
        assert "Set up the lock again" not in _text(tab, "logins")
        assert app.asked("browser_pane_logins") == [["state"], ["setup"], ["state"]]


def test_an_app_without_logins_shows_none_of_these_settings() -> None:
    with ducky() as app:  # it has neither browser_pane_logins nor browser_sites_list
        tab = _mount(app, "logins")
        assert _parts(tab) == []
        assert app.asked("browser_pane_logins") == [["state"]]  # asked once; the app doesn't have it
        assert "This version of Ducky doesn't have these settings." in tab.inner_text("#sp-logins")
        tab = _mount(app, "agents")
        assert _parts(tab) == []
        assert app.calls("prefs.set") == []


def test_another_section_takes_the_logins_away() -> None:
    with ducky(api={"browser_pane_logins": SIGNED_IN}) as app:
        tab = _mount(app, "logins")
        assert _parts(tab) == ["logins"]
        tab.click('#settings-page nav [data-section="search"]')
        assert _parts(tab) == ["search"]


DEC_23 = datetime(2026, 12, 23, 12).timestamp()  # seconds, local time: the page shows local days
SITES = {"ok": True, "all_until": 0, "pending": [],
         "sites": [{"host": "x.com", "at": DEC_23, "chat": "c1"}, {"host": "github.com", "at": DEC_23, "chat": "c2"}]}


def _sites_app(**api):
    return ducky(api={"browser_sites_list": SITES, "browser_site_remove": {"ok": True}} | api)


def _remove(tab, label: str) -> None:
    tab.click(f'[data-part="sites"] .sp-row:has-text("{label}") button:has-text("Remove")')


def test_the_sites_agents_may_use() -> None:
    with _sites_app() as app:
        tab = _mount(app, "agents")
        assert _parts(tab) == ["sites"]
        rows = tab.eval_on_selector_all('[data-part="sites"] .sp-row', "els => els.map(e => "
                                        "[e.querySelector('span').textContent, e.querySelector('button').textContent])")
        assert rows == [["x.com, allowed Dec 23", "Remove"], ["github.com, allowed Dec 23", "Remove"]]
        text = _text(tab, "sites")
        assert "Never: banks, payment and account pages." in text
        assert "No sites yet" not in text and "Every site" not in text
        assert app.asked("browser_sites_list") == [[]]
        assert app.calls("prefs.set") == []


def test_no_sites_yet() -> None:
    with _sites_app(browser_sites_list={"ok": True, "all_until": 0, "sites": [], "pending": []}) as app:
        text = _text(_mount(app, "agents"), "sites")
        assert "No sites yet. An agent asks you in the chat first." in text
        assert "Never: banks, payment and account pages." in text


def test_removing_one_site() -> None:
    with _sites_app() as app:
        tab = _mount(app, "agents")
        _answer(app, "browser_sites_list", SITES | {"sites": SITES["sites"][1:]})
        _remove(tab, "x.com")
        _wait_text(tab, "sites", "x.com", present=False)
        assert "github.com, allowed Dec 23" in _text(tab, "sites")
        assert app.asked("browser_site_remove") == [["x.com"]]
        assert app.asked("browser_sites_list") == [[], []]


def test_a_refused_remove_keeps_the_row_and_says_why() -> None:
    with _sites_app(browser_site_remove={"ok": False, "error": "Ducky is busy"}) as app:
        tab = _mount(app, "agents")
        _remove(tab, "x.com")
        _wait_said(tab, "Ducky is busy")
        assert "x.com, allowed Dec 23" in _text(tab, "sites")
        assert not tab.is_disabled('[data-part="sites"] .sp-row:has-text("x.com") button')


def test_every_site_until_tomorrow_with_remove() -> None:
    until = (datetime.now() + timedelta(days=1)).replace(hour=14, minute=5, second=0, microsecond=0).timestamp()
    with _sites_app(browser_sites_list=SITES | {"all_until": until, "sites": []}) as app:
        tab = _mount(app, "agents")
        text = _text(tab, "sites")
        assert "Every site, until 14:05 tomorrow" in text
        assert "No sites yet" not in text
        _answer(app, "browser_sites_list", SITES | {"sites": []})
        _remove(tab, "Every site")
        _wait_text(tab, "sites", "No sites yet. An agent asks you in the chat first.")
        assert app.asked("browser_site_remove") == [["*"]]


def test_every_site_that_ran_out_is_not_shown() -> None:
    with _sites_app(browser_sites_list=SITES | {"all_until": time.time() - 60, "sites": []}) as app:
        text = _text(_mount(app, "agents"), "sites")
        assert "Every site" not in text
        assert "No sites yet. An agent asks you in the chat first." in text


def test_both_sections_on_a_new_app() -> None:
    with _sites_app(browser_pane_logins=SIGNED_IN) as app:
        assert _parts(_mount(app, "logins")) == ["logins"]
        assert _parts(_mount(app, "agents")) == ["sites"]


def test_an_older_app_without_the_sites_list_leaves_it_out() -> None:
    with ducky(api={"browser_pane_logins": SIGNED_IN, "ducky_logins": {"ok": True, "accounts": []}}) as app:
        tab = _mount(app, "agents")
        assert _parts(tab) == ["ducky-logins"]
        assert "Sites agents may use" not in tab.inner_text("#sp-agents")
