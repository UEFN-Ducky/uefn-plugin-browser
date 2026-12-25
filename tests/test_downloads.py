"""The ring in the toolbar and the list of downloads (ui/downloads.js), run in Edge inside a stand-in
for Ducky's window. The app's side is the test's: it says how far a file is and hears the buttons."""

from __future__ import annotations

from fake_app import MAIN, ducky

MB = 1024 * 1024
NEW_APP = {"browser_runtime_info": {"ok": True, "features": ["downloads"]}, "browser_pane_command": {"ok": True, "downloads": []}}
LATER = "() => { const now = Date.now; Date.now = () => now() + 61000; }"
LIST = ".dl-list:not(.is-closing)"
RING = "parseFloat(document.querySelector('#downloads .dl-ring').style.strokeDashoffset) / (2 * Math.PI * 9)"


def _started(app) -> str:
    """The first page tab, once its homepage is up: its id."""
    app.wait_strip(["*UEFNDUCKY"])
    app.tab().wait_for_function("restored && features.includes('downloads')")
    return app.calls("browser.open")[0]["tab"]


def _say(app, tab: str, **more) -> None:
    app.push({"type": "browser_pane_download", "pane_id": f"{MAIN}::{tab}", "id": "d1", "name": "duck.zip", "bytes": 0,
              "total": 40 * MB, "state": "running", "why": "", "resume": False, "program": False, **more})


def _open(app) -> None:
    app.tab().click("#downloads")
    app.tab().wait_for_selector(LIST)


def _row(app, id_: str = "d1") -> dict:
    return app.tab().evaluate("""id => { const r = document.querySelector(`.dl-row[data-download="${id}"]`);
        return r && { name: r.querySelector("strong").textContent, words: r.querySelector("p").textContent,
          program: r.querySelector(".dl-program").textContent, problem: r.querySelector(".dl-problem").textContent,
          buttons: [...r.querySelectorAll("button")].map(b => b.textContent) }; }""", id_)


def _wait_row(app, id_: str = "d1", **want) -> None:
    for _ in range(100):
        row = _row(app, id_) or {}
        if want.items() <= row.items():
            return
        app.page.wait_for_timeout(30)
    raise AssertionError(f"expected {want}, got {_row(app, id_)}")


def _commands(app) -> list[list]:
    return [args for args in app.asked("browser_pane_command") if args[1:2] == ["download"] and args[2]["do"] != "list"]


def test_a_download_from_its_start_to_show_in_folder() -> None:
    with ducky(api=NEW_APP) as app:
        tab = _started(app)
        assert app.tab().is_hidden("#downloads")
        _say(app, tab, bytes=12 * MB)
        app.tab().wait_for_selector("#downloads", state="visible")
        assert app.tab().evaluate("els.menu.previousElementSibling.id") == "downloads"  # left of the account
        assert app.tab().get_attribute("#downloads", "title") == "Downloading, 30 %"
        assert abs(app.tab().evaluate(RING) - 0.7) < 0.01

        _open(app)
        _wait_row(app, name="duck.zip", words="12 of 40 MB", buttons=["Pause", "Cancel"], program="", problem="")
        app.tab().click(".dl-row button:text-is('Pause')")
        app.wait_saved(lambda: _commands(app) == [[f"{MAIN}::{tab}", "download", {"id": "d1", "do": "pause"}]], "the pause")
        _say(app, tab, bytes=12 * MB, why="Paused", resume=True)
        _wait_row(app, words="Paused, 12 of 40 MB", buttons=["Resume", "Cancel"])

        _say(app, tab, bytes=40 * MB, state="done")
        _wait_row(app, words="40 MB", buttons=["Open", "Show in folder"])
        assert app.tab().get_attribute("#downloads", "title") == "Downloads" and abs(app.tab().evaluate(RING)) < 0.01
        app.tab().click(".dl-row button:text-is('Show in folder')")
        app.wait_saved(lambda: _commands(app)[-1][2] == {"id": "d1", "do": "show"}, "the folder")


def test_a_button_keeps_its_place_while_the_file_grows() -> None:
    with ducky(api=NEW_APP) as app:
        tab = _started(app)
        _say(app, tab)
        _open(app)
        app.tab().evaluate("() => { window.first = document.querySelector('.dl-row button'); }")
        for n in range(1, 6):
            _say(app, tab, bytes=n * MB)
        _wait_row(app, words="5 of 40 MB")
        assert app.tab().evaluate("window.first === document.querySelector('.dl-row button')")


def test_a_stopped_one_says_why() -> None:
    with ducky(api=NEW_APP) as app:
        tab = _started(app)
        _say(app, tab, bytes=3 * MB)
        _open(app)
        _say(app, tab, bytes=3 * MB, state="stopped", why="The connection was lost", resume=True)
        _wait_row(app, words="The connection was lost", buttons=["Resume"])
        _say(app, tab, bytes=3 * MB, state="stopped", why="Cancelled")
        _wait_row(app, words="Cancelled", buttons=[])


def test_a_refused_button_says_so_and_a_no_does_not() -> None:
    with ducky(api=NEW_APP) as app:
        tab = _started(app)
        _say(app, tab, state="done", bytes=40 * MB)
        _open(app)
        _wait_row(app, buttons=["Open", "Show in folder"])
        app.page.evaluate("window.__apiAnswers.browser_pane_command = { ok: false, error: 'The file is gone.' }")
        app.tab().click(".dl-row button:text-is('Open')")
        _wait_row(app, problem="The file is gone.")
        app.page.evaluate("window.__apiAnswers.browser_pane_command = { ok: false, error: 'cancelled' }")
        app.tab().click(".dl-row button:text-is('Open')")
        _wait_row(app, problem="")


def test_a_file_whose_size_nobody_knows() -> None:
    with ducky(api=NEW_APP) as app:
        tab = _started(app)
        _say(app, tab, bytes=2 * MB, total=0)
        app.tab().wait_for_selector("#downloads.is-unknown")
        _open(app)
        _wait_row(app, words="2 MB")


def test_the_button_goes_a_minute_after_the_last_one_but_not_under_an_open_list() -> None:
    with ducky(api=NEW_APP) as app:
        tab = _started(app)
        _say(app, tab, state="done", bytes=40 * MB)
        app.tab().wait_for_selector("#downloads", state="visible")
        _open(app)
        app.tab().wait_for_function("document.querySelector('.dl-list p').textContent === ''")
        app.tab().evaluate(LATER)
        app.tab().click(".dl-row button:text-is('Show in folder')")
        app.wait_saved(lambda: len(_commands(app)) == 1, "the press")
        assert app.tab().is_visible("#downloads")
        app.tab().press("body", "Escape")
        app.tab().wait_for_selector("#downloads", state="hidden")


def test_the_list_has_the_files_from_before_newest_first() -> None:
    old = [{"id": f"d{n}", "name": f"f{n}.zip", "bytes": MB, "total": MB, "state": "done", "why": "", "program": False} for n in (2, 10, 9)]
    with ducky(api=NEW_APP | {"browser_pane_command": {"ok": True, "downloads": old}}) as app:
        _started(app)
        app.tab().evaluate("() => { window.openDownloads(); }")  # as the menu does
        app.tab().wait_for_selector(".dl-row")
        assert app.tab().eval_on_selector_all(".dl-row strong", "els => els.map(e => e.textContent)") == ["f10.zip", "f9.zip", "f2.zip"]
    with ducky(api=NEW_APP) as app:
        _started(app)
        app.tab().evaluate("() => { window.openDownloads(); }")
        app.tab().wait_for_selector(f"{LIST} >> text=No downloads yet.")


def test_a_program_is_warned_of_once_above_the_page_and_in_the_list() -> None:
    with ducky(api=NEW_APP) as app:
        tab = _started(app)
        bar = app.tab().locator("#download-bar")
        _say(app, tab, name="setup.exe", program=True)
        bar.wait_for()
        assert bar.inner_text().startswith("setup.exe is a program. Open it only if you trust uefnducky.org.")
        bar.locator("button").click()
        _say(app, tab, name="setup.exe", program=True, bytes=MB)
        _say(app, tab, name="setup.exe", program=True, bytes=40 * MB, state="done")
        _open(app)
        _wait_row(app, name="setup.exe", program="This is a program. Open it only if you trust the site it came from.")
        assert bar.count() == 0


def test_an_older_app_gets_the_bar_alone() -> None:
    """It sends the name when the download begins, and whether it is a program."""
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab = app.calls("browser.open")[0]["tab"]
        app.push({"type": "browser_pane_download", "pane_id": f"{MAIN}::{tab}", "name": "cat.png", "program": False})
        app.push({"type": "browser_pane_download", "pane_id": f"{MAIN}::{tab}", "name": "setup.exe", "program": True})
        app.tab().locator("#download-bar").wait_for()
        assert app.tab().is_hidden("#downloads") and app.tab().evaluate("typeof window.openDownloads") == "undefined"


def test_an_extension_from_the_store_is_no_download() -> None:
    with ducky(api=NEW_APP) as app:
        tab = _started(app)
        app.go("https://chromewebstore.google.com/detail/x")
        app.tab().wait_for_function("tabById(activeTab).url.startsWith('https://chromewebstore')")
        _say(app, tab, name="extension.crx")
        app.page.wait_for_timeout(200)
        assert app.tab().is_hidden("#downloads")
