"""What the Browser's page area says (ui/notices.js), run in Edge inside a stand-in for Ducky's
window: a page that fails or waits, a downloaded program, locked logins and the one-time offer
to lock them."""

from __future__ import annotations

from fake_app import MAIN, ducky

SITE = "https://example.com/start"
NOTICE = """() => { const n = document.getElementById('notice');
  const text = [...n.querySelectorAll('.notice-title, .notice-line')].map(e => e.textContent).join(' ');
  return { cls: n.className, text: text.replace(/\\s+/g, ' ').trim(), spin: !!n.querySelector('.notice-spin'),
           buttons: [...n.querySelectorAll('button')].map(b => b.textContent) }; }"""
BOOT_SEEN = """() => { window.__boot = [];
  window.addEventListener('message', e => { if (e.data && e.data.channel === 'browser-plugin-boot') window.__boot.push(e.data); }); }"""


def _started(app) -> str:
    """The first page tab, once its homepage is up: its id."""
    app.wait_strip(["*UEFNDUCKY"])
    return app.calls("browser.open")[0]["tab"]


def _state(app, tab: str, **state) -> None:
    """The app tells the page how that tab's page is now."""
    app.push({"type": "browser_pane_state", "pane_id": f"{MAIN}::{tab}", "url": SITE, "title": "EXAMPLE",
              "ready": True, "loading": False, "visible": True, **state})


def _notice(app) -> dict:
    return app.tab().evaluate(NOTICE)


def _until(app, check, what: str):
    for _ in range(100):
        got = _notice(app)
        if check(got):
            return got
        app.page.wait_for_timeout(50)
    raise AssertionError(f"{what}; the notice is {_notice(app)}")


def _press(app, label: str) -> None:
    app.tab().click(f"#notice button:text-is('{label}')")


def _top(app, tab: str) -> float:
    """Where the page was last placed, from the top."""
    shown = [b for b in app.calls("browser.bounds") if b["tab"] == tab and b.get("visible") and b.get("width", 0) > 0]
    return shown[-1]["y"]


def test_failed_wins_over_a_note_and_a_ready_page_says_nothing() -> None:
    with ducky() as app:
        tab = _started(app)
        _until(app, lambda n: n["cls"] == "hidden", "a ready page shows no notice")

        _state(app, tab, ready=False, failed="This site can't be reached.")
        got = _until(app, lambda n: n["cls"] == "failed", "a failed page says so")
        assert got["text"] == "This site can't be reached." and not got["spin"]

        _state(app, tab, ready=False, note="Waiting for the browser to let go of your logins…")
        got = _until(app, lambda n: n["cls"] == "note", "a waiting page says so")
        assert got["text"] == "Waiting for the browser to let go of your logins…" and got["spin"]

        _state(app, tab, ready=False, failed="It stopped.", note="Waiting…")
        assert _until(app, lambda n: n["cls"] == "failed", "failed wins")["text"] == "It stopped."

        _state(app, tab)
        _until(app, lambda n: n["cls"] == "hidden", "ready again: nothing")


def test_a_tab_off_screen_paints_only_when_it_is_shown() -> None:
    with ducky() as app:
        first = _started(app)
        app.tab().click("#newtab")
        app.wait_strip(["UEFNDUCKY", "*UEFNDUCKY"])
        _until(app, lambda n: n["cls"] == "hidden", "the new tab is up")

        _state(app, first, ready=False, failed="Off screen and broken.")
        app.page.wait_for_timeout(300)
        assert _notice(app)["cls"] == "hidden"

        app.tab().click(f'.ptab[data-tab="{first}"]')
        assert _until(app, lambda n: n["cls"] == "failed", "shown: its notice")["text"] == "Off screen and broken."


def test_a_downloaded_program_gets_a_bar_that_takes_room() -> None:
    with ducky() as app:
        tab = _started(app)
        _state(app, tab)
        app.page.wait_for_timeout(400)
        top = _top(app, tab)
        bar = app.tab().locator("#download-bar")

        app.push({"type": "browser_pane_download", "pane_id": f"{MAIN}::{tab}", "name": "cat.png", "program": False})
        app.page.wait_for_timeout(300)
        assert bar.count() == 0

        app.push({"type": "browser_pane_download", "pane_id": f"{MAIN}::{tab}", "name": "setup.exe", "program": True})
        bar.wait_for()
        assert bar.inner_text().startswith("setup.exe is a program. Open it only if you trust example.com.")
        app.wait_saved(lambda: _top(app, tab) > top, "the page moving down under the bar")

        bar.locator("button").click()
        assert bar.count() == 0
        app.wait_saved(lambda: abs(_top(app, tab) - top) < 1, "the page taking its room back")

        # Another tab shown: the bar goes with its tab.
        app.push({"type": "browser_pane_download", "pane_id": f"{MAIN}::{tab}", "name": "setup.exe", "program": True})
        bar.wait_for()
        app.tab().click("#newtab")
        bar.wait_for(state="detached")

        # On its own after 20 s.
        app.tab().click(f'.ptab[data-tab="{tab}"]')
        app.push({"type": "browser_pane_download", "pane_id": f"{MAIN}::{tab}", "name": "tool.msi", "program": True})
        bar.wait_for()
        app.page.wait_for_timeout(19000)
        assert bar.count() == 1
        bar.wait_for(state="detached", timeout=3000)


def test_locked_logins_look_like_a_locked_door() -> None:
    with ducky(answers={"browser.logins": {"ok": True}}) as app:
        tab = _started(app)
        app.page.evaluate(BOOT_SEEN)

        _state(app, tab, ready=False, locked="locked", locked_why="They lock while Ducky is closed.")
        got = _until(app, lambda n: n["cls"] == "locked", "the locked screen")
        assert got["text"] == "Your logins are locked They lock while Ducky is closed."
        assert got["buttons"] == ["Unlock", "Open a private window"]

        _press(app, "Unlock")
        app.wait_saved(lambda: {"action": "unlock"} in app.calls("browser.logins"), "the unlock")
        _press(app, "Open a private window")
        app.wait_saved(lambda: any(m["type"] == "private-window" for m in app.page.evaluate("window.__boot")),
                       "the private window")

        _state(app, tab, ready=False, locked="unlocking")
        got = _until(app, lambda n: n["text"] == "Answer Windows Hello…", "waiting for Hello")
        assert got["buttons"] == []

        _state(app, tab, ready=False, locked="busy", locked_why="Locking your Browser logins…")
        got = _until(app, lambda n: n["cls"] == "note", "logins being locked")
        assert got["text"] == "Locking your Browser logins…" and got["spin"] and got["buttons"] == []

        # Hello cancelled: the same screen again, no error, nothing lost.
        app.page.evaluate("window.__answers['browser.logins'] = {ok: false, error: 'cancelled', vault: 'locked'}")
        _state(app, tab, ready=False, locked="locked", locked_why="")
        _press(app, "Unlock")
        app.page.wait_for_timeout(300)
        got = _notice(app)
        assert got["text"] == "Your logins are locked" and got["buttons"] == ["Unlock", "Open a private window"]
        assert "forget" not in [c["action"] for c in app.calls("browser.logins")]

        # Any other refusal is said under it.
        app.page.evaluate("window.__answers['browser.logins'] = {ok: false, error: 'busy', vault: 'locked'}")
        _press(app, "Unlock")
        _until(app, lambda n: "That didn't work: busy" in n["text"], "the refusal")


def test_hello_reset_or_blocked() -> None:
    with ducky(answers={"browser.logins": {"ok": True}}) as app:
        tab = _started(app)
        app.page.evaluate(BOOT_SEEN)

        _state(app, tab, ready=False, locked="gone")
        got = _until(app, lambda n: n["cls"] == "locked", "the reset screen")
        assert got["text"] == "Windows Hello was reset, so these saved logins can't be opened any more"
        assert got["buttons"] == ["Start fresh", "Not now"]
        _press(app, "Start fresh")
        app.wait_saved(lambda: {"action": "fresh"} in app.calls("browser.logins"), "starting fresh")
        _press(app, "Not now")
        got = _until(app, lambda n: n["buttons"] == ["Open a private window"], "not now")
        assert got["text"] == "These saved logins stay closed."

        _state(app, tab, ready=False, locked="blocked", locked_why="Windows Hello can't see you: the camera is off.")
        got = _until(app, lambda n: n["buttons"] == ["Try again", "Open a private window"], "the blocked screen")
        assert got["text"] == "Windows Hello can't see you: the camera is off. You can use your PIN."
        _press(app, "Try again")
        app.wait_saved(lambda: {"action": "unlock"} in app.calls("browser.logins"), "trying again")

        _state(app, tab, ready=False, locked="blocked", locked_why="Remote View can't answer Windows Hello.")
        got = _until(app, lambda n: n["text"] == "Remote View can't answer Windows Hello.", "no PIN line")
        assert got["buttons"] == ["Try again", "Open a private window"]

        _state(app, tab)
        _until(app, lambda n: n["cls"] == "hidden", "unlocked: the page")


KEPT = {"ok": True, "account": "me", "others": False, "vault": "none", "why": "", "hello": "", "kept": True}


def _offer(app):
    return app.tab().locator("#lock-offer")


def test_the_lock_offer_comes_once_and_never_again() -> None:
    with ducky(answers={"browser.logins": KEPT}) as app:
        app.page.evaluate(BOOT_SEEN)
        tab = _started(app)
        card = _offer(app)
        card.wait_for()
        assert card.inner_text().startswith("Lock your logins with Windows Hello while Ducky is closed?")
        assert {"id": "lockOffered", "value": True} in app.calls("prefs.set")
        top_h = app.tab().evaluate("() => document.getElementById('content').getBoundingClientRect().height")

        card.locator("button:text-is('Turn on')").click()
        assert card.count() == 0
        app.wait_saved(lambda: any(m["type"] == "settings" and m.get("section") == "logins"
                                   for m in app.page.evaluate("window.__boot")), "the settings")
        assert app.tab().evaluate("() => document.getElementById('content').getBoundingClientRect().height") > top_h

        asked = len(app.calls("browser.logins"))
        for _ in range(3):
            _state(app, tab, loading=True)
            _state(app, tab)
        app.page.wait_for_timeout(400)
        assert card.count() == 0 and len(app.calls("browser.logins")) == asked

    # The next start: it was offered, so never again.
    with ducky(prefs={"lockOffered": True}, answers={"browser.logins": KEPT}) as app:
        _started(app)
        app.page.wait_for_timeout(500)
        assert _offer(app).count() == 0 and app.calls("browser.logins") == []


def test_no_offer_without_a_kept_sign_in_hello_or_with_a_choice_made() -> None:
    for prefs, answer in (({}, {**KEPT, "kept": False}),
                          ({}, {**KEPT, "hello": "This PC has no Windows Hello."}),
                          ({"logins": "keep"}, KEPT)):
        with ducky(prefs=prefs, answers={"browser.logins": answer}) as app:
            _started(app)
            app.page.wait_for_timeout(500)
            assert _offer(app).count() == 0, (prefs, answer)
            assert not any(c.get("id") == "lockOffered" for c in app.calls("prefs.set")), (prefs, answer)


def test_no_thanks_closes_it_for_good() -> None:
    with ducky(answers={"browser.logins": KEPT}) as app:
        _started(app)
        card = _offer(app)
        card.wait_for()
        card.locator("button:text-is('No thanks')").click()
        assert card.count() == 0
        assert app.saved("prefs").get("lockOffered") is True
