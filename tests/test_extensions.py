"""The puzzle button, an extension's window and the extensions' settings (ui/extensions.js), run in
Edge inside a stand-in for Ducky's window."""

from __future__ import annotations

from contextlib import contextmanager

from fake_app import MAIN, ducky, is_on

BLOCKER = "abcdefghijklmnopabcdefghijklmnop"
NOTES = "ponmlkjihgfedcbaponmlkjihgfedcba"
QUIET = "aaaabbbbccccddddaaaabbbbccccdddd"
LINK = f"https://chromewebstore.google.com/detail/blocker/{BLOCKER}"
RUNTIME = {"ok": True, "features": ["profiles", "extensions"]}
PANE = f"{MAIN}::xpopup"


def _ext(id_: str, name: str, **more) -> dict:
    return {"id": id_, "name": name, "version": "1.0", "description": f"{name} for every page.", "icon": "", "on": True,
            "popup": True, "options": True, "rights": ["Read every page"], "update": "", "wants": [], "error": "", **more}


ALL = [_ext(BLOCKER, "Blocker"), _ext(NOTES, "Notes", popup=False), _ext(QUIET, "Quiet", on=False)]

# The app's side of the settings: the person's extensions (those of ""), and what it says to the next change.
STORE = """(start) => {
  window.__kept = start;       // whose -> their extensions
  window.__asked = [];         // [action, what it was sent]
  window.__next = null;        // the answer to the next change, or a promise of one
  window.pywebview.api.browser_pane_logins = async (action, text) => {
    const p = JSON.parse(text);
    const mine = window.__kept[p.profile] = window.__kept[p.profile] || [];
    if (action === "extensions") return { ok: true, extensions: JSON.parse(JSON.stringify(mine)) };
    window.__asked.push([action, p]);
    const said = await window.__next;
    window.__next = null;
    if (said && !said.ok) return said;
    const ext = mine.find((x) => x.id === p.id);
    if (action === "extension_add") mine.push(window.__store);
    if (action === "extension_set") ext.on = p.on;
    if (action === "extension_remove") mine.splice(mine.indexOf(ext), 1);
    if (action === "extension_update") Object.assign(ext, { version: ext.update, update: "", wants: [] });
    return { ok: true };
  };
}"""


@contextmanager
def _browser(extensions: list[dict]):
    """The Browser on an app with extensions, its homepage up."""
    api = {"browser_runtime_info": RUNTIME, "browser_pane_logins": {"ok": True, "extensions": extensions}}
    with ducky(api=api) as app:
        app.wait_strip(["*UEFNDUCKY"])
        app.tab().wait_for_selector("#extensions", state="visible")
        yield app


def _open_list(app) -> list[str]:
    tab = app.tab()
    tab.click("#extensions")
    tab.wait_for_selector(".ext-list .ext-more")
    return tab.eval_on_selector_all(".ext-list button", "els => els.map(e => e.querySelector('.ext-name')?.textContent || e.textContent)")


def _open_window(app) -> None:
    _open_list(app)
    app.tab().click(".ext-item:has-text('Blocker')")
    app.page.wait_for_function("window.__calls.some(c => c.method === 'browser.bounds' && c.params.tab === 'xpopup')")


def _bounds(app) -> dict:
    return [b for b in app.calls("browser.bounds") if b["tab"] == "xpopup"][-1]


def _wait_closed(app) -> None:
    app.tab().wait_for_selector(".ext-window", state="detached")
    app.page.wait_for_function("window.__calls.some(c => c.method === 'browser.close' && c.params.tab === 'xpopup')")


# ── The list and the window ──


def test_the_list_shows_what_is_on_and_leads_to_the_settings() -> None:
    with _browser(ALL) as app:
        assert _open_list(app) == ["Blocker", "Notes", "Manage extensions"]
        app.page.wait_for_timeout(400)
        assert len(app.calls("browser.bounds")[-1]["holes"]) == 1  # the page stays up around it
        app.tab().click(".ext-more")
        app.tab().wait_for_function("tabById(activeTab).url === 'ducky://settings/extensions'")
        app.tab().wait_for_selector(".ext-list", state="detached")


def test_without_extensions_it_says_where_to_get_them() -> None:
    with _browser([]) as app:
        assert _open_list(app) == ["Add extensions from the Chrome Web Store"]


def test_a_list_that_cannot_be_read_says_why() -> None:
    with _browser([]) as app:
        app.page.evaluate("window.__apiAnswers.browser_pane_logins = {ok: false, error: 'Your logins are locked.'}")
        _open_list(app)
        assert app.tab().inner_text(".ext-list .ext-bad") == "Your logins are locked."


def test_an_extensions_window_opens_on_a_frame_as_big_as_it_wants() -> None:
    with _browser(ALL) as app:
        _open_window(app)
        assert {"tab": "xpopup", "url": f"ducky-extension:{BLOCKER}/popup"} in app.calls("browser.open")
        first = _bounds(app)
        assert first["visible"] is True and first["holes"] == []

        app.push({"type": "browser_pane_state", "pane_id": PANE, "extension": BLOCKER, "ready": True, "size": [260, 180]})
        app.page.wait_for_function("window.__calls.some(c => c.params.tab === 'xpopup' && c.params.width === 260 && c.params.height === 180)")
        frame = app.tab().evaluate("(() => { const r = document.querySelector('.ext-window').getBoundingClientRect();"
                                   " return [r.left, r.top, r.right, r.bottom]; })()")
        now = _bounds(app)
        assert frame[0] < now["x"] and frame[1] < now["y"]
        assert now["x"] + 260 < frame[2] and now["y"] + 180 < frame[3]

        # Never bigger than the panel, and it moves with it.
        app.push({"type": "browser_pane_state", "pane_id": PANE, "extension": BLOCKER, "ready": True, "size": [5000, 5000]})
        app.page.wait_for_function("window.__calls.some(c => c.params.tab === 'xpopup' && c.params.width === 800)")
        assert _bounds(app)["y"] + _bounds(app)["height"] <= 520
        app.page.evaluate(f"document.querySelector('iframe[data-tab=\"{MAIN}\"]').style.width = '500px'")
        app.page.wait_for_function("window.__calls.some(c => c.params.tab === 'xpopup' && c.params.width < 500 && c.params.width > 400)")
        assert _bounds(app)["x"] > 0
        assert app.strip() == ["*UEFNDUCKY"]


def test_the_window_closes_by_itself_with_escape_and_with_a_press_outside() -> None:
    ways = (
        lambda app: app.push({"type": "browser_pane_close_window", "pane_id": PANE}),
        lambda app: app.tab().press("body", "Escape"),
        lambda app: app.tab().click("#tabstrip", position={"x": 500, "y": 10}),
    )
    with _browser(ALL) as app:
        for close in ways:
            app.page.evaluate("window.__calls.length = 0")
            _open_window(app)
            close(app)
            _wait_closed(app)
            assert len([c for c in app.calls("browser.close") if c["tab"] == "xpopup"]) == 1
        assert app.strip() == ["*UEFNDUCKY"]


def test_a_window_that_cannot_open_says_why() -> None:
    with _browser(ALL) as app:
        app.page.evaluate("window.__answers['browser.open'] = {ok: false, error: 'Blocker is switched off.'}")
        _open_list(app)
        app.tab().click(".ext-item:has-text('Blocker')")
        app.tab().wait_for_selector(".ext-window .ext-bad")
        assert app.tab().inner_text(".ext-window .ext-bad") == "Blocker is switched off."


def test_one_without_a_window_opens_its_options() -> None:
    with _browser(ALL) as app:
        _open_list(app)
        app.tab().click(".ext-item:has-text('Notes')")
        app.page.wait_for_function("url => window.__calls.some(c => c.method === 'browser.open' && c.params.url === url)",
                                   arg=f"ducky-extension:{NOTES}/options")
        assert not [c for c in app.calls("browser.open") if c["tab"] == "xpopup"]


def test_no_button_on_todays_app_or_in_a_private_window() -> None:
    private = f"{MAIN}~private1"
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        app.page.wait_for_timeout(300)
        assert app.tab().is_hidden("#extensions")
    with ducky(tabs=(private,), api={"browser_runtime_info": RUNTIME}) as app:
        app.wait_strip(["*UEFNDUCKY"], private)
        app.page.wait_for_timeout(300)
        assert app.tab(private).is_hidden("#extensions")


# ── The settings ──


@contextmanager
def _settings(kept: dict[str, list[dict]], tab: str = MAIN, runtime: dict = RUNTIME, **more):
    """The extensions' settings alone, in a box of the test's own, on an app that keeps *kept*."""
    with ducky(api={"browser_runtime_info": runtime}, tabs=(tab,), **more) as app:
        app.wait_strip(["*UEFNDUCKY"], tab)
        app.tab(tab).wait_for_selector("#extensions", state="visible")
        app.page.evaluate(STORE, kept)
        app.page.evaluate("ext => { window.__store = ext; }", _ext(BLOCKER, "Blocker"))
        _mount(app, tab)
        yield app


def _mount(app, tab: str = MAIN) -> None:
    app.tab(tab).evaluate("""() => { document.getElementById('box')?.remove();
        const box = document.createElement('div'); box.id = 'box';
        box.style.cssText = 'position:fixed;inset:0;overflow:auto;background:#111;z-index:999';
        document.body.append(box); extensionSettings.mount(box); }""")


def _wait_rows(app, want: list[str], tab: str = MAIN) -> None:
    app.tab(tab).wait_for_function("want => JSON.stringify([...document.querySelectorAll('.ext-row strong')]"
                                   ".map(e => e.textContent)) === JSON.stringify(want)", arg=want)


def _wait_said(app, text: str) -> None:
    app.tab().wait_for_function("text => document.querySelector('.ext-settings [role=status]').textContent === text", arg=text)


def _asked(app) -> list:
    return app.page.evaluate("window.__asked")


def _add(app, tab: str = MAIN) -> None:
    app.tab(tab).fill(".ext-settings input[type=text]", LINK)
    app.tab(tab).click(".ext-settings button:text-is('Add')")


def test_adding_waits_for_the_persons_yes() -> None:
    with _settings({"": []}) as app:
        tab = app.tab()
        tab.wait_for_selector("text=No extensions yet.")
        assert "never an agent or a plugin" in tab.inner_text(".ext-settings")
        app.page.evaluate("() => { window.__next = new Promise((done) => { window.__answer = done; }); }")
        _add(app)
        _wait_said(app, "Getting it from the store… Ducky asks you before it is added.")
        assert tab.is_disabled(".ext-settings button:text-is('Add')")
        # Still waiting after a look at another tab.
        _mount(app)
        assert tab.is_disabled(".ext-settings button:text-is('Add')")

        app.page.evaluate("window.__answer({ok: true})")
        _wait_rows(app, ["Blocker"])
        assert _asked(app) == [["extension_add", {"profile": "", "link": LINK}]]
        assert is_on(tab, ".ext-row [role=switch]") and tab.is_enabled(".ext-settings button:text-is('Add')")
        assert tab.is_hidden(".ext-settings [role=status]")


def test_a_no_and_an_error_when_adding() -> None:
    with _settings({"": []}) as app:
        app.page.evaluate("window.__next = {ok: false, error: 'cancelled'}")
        _add(app)
        _wait_said(app, "Nothing was added.")
        app.page.evaluate("window.__next = {ok: false, error: 'The store has no such extension.'}")
        app.tab().press(".ext-settings input[type=text]", "Enter")
        _wait_said(app, "The store has no such extension.")
        assert app.tab().query_selector(".ext-row") is None
        assert app.tab().input_value(".ext-settings input[type=text]") == LINK  # to try again


def test_the_link_of_the_open_store_page() -> None:
    with _settings({"": []}) as app:
        tab = app.tab()
        fill = "button:text-is('Add the extension from the open tab')"
        assert tab.is_hidden(fill)
        tab.evaluate("url => openTab(url)", LINK)
        _mount(app)
        tab.click(fill)
        assert tab.input_value(".ext-settings input[type=text]") == LINK
        assert _asked(app) == []


def test_switching_and_removing() -> None:
    with _settings({"": [_ext(BLOCKER, "Blocker"), _ext(NOTES, "Notes", error="It can't be read.")]}) as app:
        tab = app.tab()
        _wait_rows(app, ["Blocker", "Notes"])
        row = f'.ext-row[data-extension="{BLOCKER}"]'
        assert tab.inner_text(f'.ext-row[data-extension="{NOTES}"] .ext-bad') == "It can't be read."
        assert not tab.is_visible(f"{row} li")  # what it may do is folded away
        tab.click(f"{row} summary")
        assert tab.inner_text(f"{row} li") == "Read every page"

        tab.click(f"{row} [role=switch]")
        app.page.wait_for_function("window.__kept[''][0].on === false")
        tab.wait_for_function("row => { const s = document.querySelector(row + ' [role=switch]'); return s.ariaChecked === 'false' && !s.disabled; }", arg=row)

        # Refused: the switch goes back, with the reason.
        app.page.evaluate("window.__next = {ok: false, error: 'Close its page first.'}")
        tab.click(f"{row} [role=switch]")
        tab.wait_for_selector(f"{row} .ext-bad:text-is('Close its page first.')")
        assert not is_on(tab, f"{row} [role=switch]")

        tab.click(f"{row} button:text-is('Remove')")
        _wait_rows(app, ["Notes"])
        assert [a for a, _ in _asked(app)] == ["extension_set", "extension_set", "extension_remove"]
        assert _asked(app)[-1][1] == {"profile": "", "id": BLOCKER}


def test_an_update_that_wants_more_says_what() -> None:
    with _settings({"": [_ext(BLOCKER, "Blocker", update="2.1", wants=["Read your bookmarks"])]}) as app:
        tab = app.tab()
        _wait_rows(app, ["Blocker"])
        text = tab.inner_text(".ext-update")
        assert "Version 2.1 wants new rights:" in text and "Read your bookmarks" in text
        app.page.evaluate("window.__next = {ok: false, error: 'cancelled'}")
        tab.click(".ext-update button")
        tab.wait_for_selector(".ext-row >> text=Nothing was updated.")
        tab.click(".ext-update button")
        tab.wait_for_selector(".ext-update", state="detached")
        assert "2.1" in tab.inner_text(".ext-row")
        assert _asked(app)[-1] == ["extension_update", {"profile": "", "id": BLOCKER}]


STORE_BUTTON = ".ext-settings button:text-is('Open the Chrome Web Store')"
LINK_BOX = ".ext-settings input[type=text]"


def test_an_app_that_can_do_the_stores_button_leads_there_first() -> None:
    with _settings({"": []}, runtime=RUNTIME | {"features": ["extensions", "store_page"]}) as app:
        tab = app.tab()
        tab.wait_for_selector("text=Press Add to Chrome there.")
        assert not tab.is_visible(LINK_BOX)  # folded away
        tab.click(".ext-by-link summary")
        _add(app)
        _wait_rows(app, ["Blocker"])
        tab.click(STORE_BUTTON)
        tab.wait_for_function("tabById(activeTab).url.startsWith('https://chromewebstore.google.com')")


def test_an_older_app_shows_the_link_box_first() -> None:
    with _settings({"": []}) as app:
        tab = app.tab()
        assert tab.is_visible(LINK_BOX) and tab.is_visible(STORE_BUTTON)
        assert tab.query_selector(".ext-by-link") is None and "Press Add to Chrome" not in tab.inner_text(".ext-settings")
        above = "([a, b]) => document.querySelector(a).getBoundingClientRect().top < document.querySelector(b).getBoundingClientRect().top"
        assert tab.evaluate(above, [".ext-settings input", ".ext-settings .ext-buttons:nth-child(2) button"])


def test_one_added_on_the_stores_page_shows_up_by_itself() -> None:
    with _settings({"": []}) as app:
        app.tab().wait_for_selector("text=No extensions yet.")
        app.page.evaluate("window.__kept[''].push(window.__store)")
        app.push({"type": "browser_extensions"})
        _wait_rows(app, ["Blocker"])
