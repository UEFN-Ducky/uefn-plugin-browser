"""A Browser window's pages come back after a restart, and nothing that goes wrong on the way may
cost the person their tabs. Run on tests/fake_app.py, which saves by the app's own rules."""

from __future__ import annotations

from fake_app import HOME, LOCKED, MAIN, ducky

TWO = f"{MAIN}~two"


def _windows(app) -> dict[str, list[str]]:
    """The saved windows: each one's page addresses."""
    return {tab: [t["url"] for t in w["tabs"]] for tab, w in app.saved("windows").get("windows", {}).items()}


def _window(*urls: str, at: int = 1, active: int = 0) -> dict:
    tabs = [{"id": f"p{i}", "url": url, "title": url.split("//")[1].split(".")[0].upper()} for i, url in enumerate(urls)]
    return {"tabs": tabs, "active": tabs[active]["id"], "at": at}


def _open_menu(app) -> list[str]:
    app.page.click(".plugin-header-btn")
    app.page.wait_for_selector(".browser-win-menu")
    return app.page.eval_on_selector_all(".browser-win-head", "els => els.map(e => e.textContent)")


def test_two_windows_with_three_pages_come_back_after_a_restart() -> None:
    with ducky(tabs=(MAIN, TWO)) as app:
        app.go("a.com")
        app.wait_strip(["*A"])
        app.tab().click("#newtab")
        app.go("b.com")
        app.wait_strip(["A", "*B"])
        app.go("c.com", TWO)
        app.wait_strip(["*C"], TWO)
        app.wait_saved(lambda: _windows(app) == {MAIN: ["https://a.com", "https://b.com"], TWO: ["https://c.com"]})

        app.restart()
        app.wait_strip(["A", "*B"])
        app.wait_strip(["*C"], TWO)
        app.page.wait_for_timeout(300)
        # One page loads in each window, not every one.
        assert app.loaded(MAIN) == ["https://b.com"] and app.loaded(TWO) == ["https://c.com"]
        assert _open_menu(app) == ["Copen", "B2 tabs"]  # the newest change first
        assert app.page.eval_on_selector_all(".browser-win-page", "els => els.map(e => e.textContent)") == ["C", "A", "B"]


def test_a_window_closed_with_its_pages_opens_again_from_the_globe() -> None:
    with ducky(tabs=(MAIN, TWO)) as app:
        app.go("a.com", TWO)
        app.wait_saved(lambda: _windows(app).get(TWO) == ["https://a.com"])
        app.page.click(f'[data-tab-id="{TWO}"] .editor-tab-close-btn')
        app.wait_saved(lambda: TWO not in app.disk.tabs["main"], "closing the editor tab")
        app.restart()
        assert "Aclosed×" in _open_menu(app)
        app.page.click('.browser-win-head:has-text("closed")')
        app.wait_strip(["*A"], TWO)


def test_a_title_that_comes_after_the_address_is_saved_soon_too() -> None:
    with ducky() as app:
        app.go("a.com")
        app.wait_saved(lambda: _windows(app) == {MAIN: ["https://a.com"]})
        page = app.saved("windows")["windows"][MAIN]["active"]
        app.push({"type": "browser_pane_state", "pane_id": f"{MAIN}::{page}", "url": "https://a.com", "title": "The real title",
                  "ready": True, "loading": False})
        app.wait_saved(lambda: app.saved("windows")["windows"][MAIN]["tabs"][0]["title"] == "The real title", "the title")


def test_closing_the_last_page_forgets_the_window() -> None:
    with ducky(tabs=(MAIN, TWO)) as app:
        app.go("a.com", TWO)
        app.wait_saved(lambda: TWO in _windows(app))
        app.tab(TWO).click(".ptab-close")
        app.page.wait_for_selector(f'[data-tab-id="{TWO}"]', state="detached")
        app.wait_saved(lambda: TWO not in _windows(app), "forgetting the window")


def test_tabs_locked_at_the_start_come_back_and_are_never_replaced() -> None:
    """The account's key can take a while after a start. Until then a read looks like "nothing saved"."""
    mine = {"v": 1, "windows": {MAIN: _window("https://a.com", "https://b.com", active=1)}}
    with ducky(saved={"windows": mine}, locked=True) as app:
        note = app.tab().wait_for_selector("#savenote:not(:empty)", timeout=15000)
        assert note.text_content() == f"{LOCKED} Your saved tabs come back by themselves."
        app.wait_strip(["*UEFNDUCKY"])  # the Browser works meanwhile
        assert app.saved("windows") == mine

        app.disk.locked = False
        app.wait_strip(["A", "*B"])  # and the homepage opened meanwhile is gone
        app.tab().wait_for_selector("#savenote:empty", state="attached")
        app.page.wait_for_timeout(1500)
        assert _windows(app) == {MAIN: ["https://a.com", "https://b.com"]}


def test_a_lock_that_ends_between_a_read_and_its_save_costs_no_window() -> None:
    both = {"v": 1, "windows": {MAIN: _window("https://a.com"), TWO: _window("https://two.com")}}
    with ducky(saved={"windows": both}) as app:
        app.wait_strip(["*A"])
        app.disk.blinks = 1
        app.go("b.com")
        app.wait_saved(lambda: _windows(app).get(MAIN) == ["https://b.com"])
        assert app.disk.blinks == 0 and _windows(app).get(TWO) == ["https://two.com"]


def test_a_page_opened_while_locked_stays_next_to_the_saved_ones() -> None:
    mine = {"v": 1, "windows": {MAIN: _window("https://a.com")}}
    with ducky(saved={"windows": mine}, locked=True) as app:
        app.wait_strip(["*UEFNDUCKY"], MAIN)
        app.go("news.com")
        app.wait_strip(["*NEWS"])
        app.disk.locked = False
        app.wait_strip(["A", "*NEWS"])
        app.wait_saved(lambda: _windows(app) == {MAIN: ["https://a.com", "https://news.com"]})


def test_the_page_may_start_before_the_boot_script() -> None:
    with ducky(saved={"windows": {"v": 1, "windows": {MAIN: _window("https://a.com")}}}, boot_after=600) as app:
        app.wait_strip(["*A"])
        # Answered as soon as the script is there, not at the page's next try.
        assert app.page.evaluate("performance.now()") < 2500
        app.go("b.com")
        app.wait_saved(lambda: _windows(app) == {MAIN: ["https://b.com"]})


def test_a_slow_answer_still_brings_the_tabs_back() -> None:
    saved = {"windows": {"v": 1, "windows": {MAIN: _window("https://a.com", "https://b.com")}}, "shield": {"v": 1, "off": []}}
    with ducky(saved=saved, slow=3500) as app:
        app.wait_strip(["*A", "B"])
        assert app.loaded() == ["https://a.com"]  # no homepage opened in between


def test_the_tabs_never_wait_for_an_app_that_is_busy_with_the_logins() -> None:
    saved = {"windows": {"v": 1, "windows": {MAIN: _window("https://a.com", "https://b.com")}}}
    with ducky(saved=saved, boot_after=600) as app:
        app.page.evaluate("() => { window.__apiAnswers.browser_pane_logins = new Promise((done) => { window.__loginsAnswer = done; }); }")
        app.wait_strip(["*A", "B"])
        assert app.tab().text_content("#savenote") == "" and app.tab().evaluate("features") == []
        # The answer comes after all: private windows are offered from then on.
        app.page.evaluate("window.__loginsAnswer({ ok: true })")
        app.tab().wait_for_function("features.includes('private')")


def test_an_address_typed_while_the_browser_still_starts_is_not_lost() -> None:
    saved = {"windows": {"v": 1, "windows": {MAIN: _window("https://old.com")}}, "shield": {"v": 1, "off": []}}
    with ducky(saved=saved, slow=1500) as app:
        app.go("a.com")
        app.wait_strip(["OLD", "*A"])
        assert app.loaded() == ["https://a.com"]
        app.wait_saved(lambda: _windows(app) == {MAIN: ["https://old.com", "https://a.com"]})


def test_an_endless_address_is_not_saved_over_the_last_good_one() -> None:
    with ducky() as app:
        app.go("a.com")
        app.wait_saved(lambda: _windows(app) == {MAIN: ["https://a.com"]})
        page = app.saved("windows")["windows"][MAIN]["active"]
        app.push({"type": "browser_pane_state", "pane_id": f"{MAIN}::{page}", "url": "https://a.com/?" + "x" * 9000,
                  "title": "T" * 900, "ready": True, "loading": False})
        app.go("b.com")
        app.wait_saved(lambda: _windows(app) == {MAIN: ["https://b.com"]})
        assert len(str(app.disk.rows)) < 2000


def test_two_ducky_windows_never_drop_each_others_pages() -> None:
    with ducky() as app:
        other = app.another(TWO)
        for n in range(3):
            app.go(f"a{n}.com")
            other.go(f"b{n}.com", TWO)
            app.page.wait_for_timeout(600)
        app.wait_saved(lambda: _windows(app) == {MAIN: ["https://a2.com"], TWO: ["https://b2.com"]})


def test_a_refused_save_is_said_and_tried_again() -> None:
    with ducky(refusals=True) as app:
        app.go("a.com")
        app.wait_saved(lambda: _windows(app) == {MAIN: ["https://a.com"]})
        app.disk.refuse = "the disk is full"
        app.go("b.com")
        note = app.tab().wait_for_selector("#savenote:not(:empty)", timeout=15000)
        assert note.text_content() == "Tabs couldn't be saved: the disk is full"
        app.disk.refuse = ""
        app.wait_saved(lambda: _windows(app) == {MAIN: ["https://b.com"]})
        app.tab().wait_for_selector("#savenote:empty", state="attached")


def test_only_real_changes_are_saved() -> None:
    with ducky() as app:
        app.go("a.com")
        app.wait_saved(lambda: _windows(app) == {MAIN: ["https://a.com"]})
        app.page.wait_for_timeout(11000)  # past the time a new page's own title may take
        app.disk.saves.clear()
        page = app.saved("windows")["windows"][MAIN]["active"]
        for n in range(20):  # a page counting in its title
            app.push({"type": "browser_pane_state", "pane_id": f"{MAIN}::{page}", "url": "https://a.com",
                      "title": f"({n}) A", "ready": True, "loading": False})
            app.page.wait_for_timeout(100)
        assert app.disk.saves.count("windows") == 0
        app.page.evaluate("document.querySelector('iframe').contentWindow.postMessage("
                          "{channel: 'browser-plugin-boot', type: 'hello'}, '*')")
        app.page.wait_for_timeout(700)
        assert app.disk.saves.count("windows") == 0


def test_at_most_twenty_closed_windows_are_kept() -> None:
    old = {f"{MAIN}~old{i}": _window(f"https://n{i}.com", at=i) for i in range(30)}
    with ducky(saved={"windows": {"v": 1, "windows": old}}) as app:
        app.go("a.com")
        app.wait_saved(lambda: MAIN in _windows(app))
        left = _windows(app)
        assert len(left) == 21 and f"{MAIN}~old29" in left and f"{MAIN}~old9" not in left


def test_each_account_has_its_own_tabs() -> None:
    with ducky(account="me") as app:
        app.go("a.com")
        app.wait_saved(lambda: _windows(app) == {MAIN: ["https://a.com"]})

        def switch(account: str) -> None:
            app.disk.account = account
            app.push({"type": "duckyos_account_changed", "account": account})

        switch("friend")  # someone else on this PC: none of my pages, on screen or saved
        app.wait_strip(["*UEFNDUCKY"])
        app.go("b.com")
        app.wait_saved(lambda: _windows(app) == {MAIN: ["https://b.com"]})
        switch("me")
        app.wait_strip(["*A"])
        assert "https://b.com" not in str(app.disk.rows["me"])


def test_pages_opened_signed_out_stay_after_signing_in() -> None:
    with ducky(account="") as app:
        app.go("a.com")
        app.wait_saved(lambda: _windows(app) == {MAIN: ["https://a.com"]})
        app.disk.rows["me"] = {"windows": '{"v": 1, "windows": {"%s": {"tabs": [{"id": "x1", "url": "https://mine.com", '
                                          '"title": "MINE"}], "active": "x1", "at": 5}}}' % MAIN}
        app.disk.account = "me"
        app.push({"type": "duckyos_account_changed", "account": "me"})
        app.wait_strip(["MINE", "*A"])
        app.wait_saved(lambda: _windows(app) == {MAIN: ["https://mine.com", "https://a.com"]})


def test_another_plugins_page_gets_nothing() -> None:
    """The boot script hears every panel: only the Browser's own pages may ask for the saved tabs."""
    mine = {"v": 1, "windows": {MAIN: _window("https://secret.com")}}
    with ducky(saved={"windows": mine}, tabs=(), api={"browser_sites_list": {"sites": ["secret.com"]}}) as app:
        app.page.route("**/plugin-ui/evil/**", lambda r: r.fulfill(content_type="text/html", body="""<script>
            window.got = [];
            addEventListener("message", (e) => window.got.push(e.data));
            const say = (m) => parent.postMessage({ channel: "browser-plugin-boot", id: "1", tab: "%s", ...m }, "*");
            setInterval(() => { say({ type: "load" }); say({ type: "history" });
              say({ type: "app", name: "browser_sites_list", args: [] }); say({ type: "settings" });
              say({ type: "clear-history" }); say({ type: "profile", op: "add" });
              say({ type: "window-state", value: null }); }, 50);
        </script>""" % MAIN))
        app.page.evaluate("""() => { const f = document.createElement("iframe"); f.id = "evil";
            f.src = "/plugin-ui/evil/browser/ui/index.html"; document.body.append(f); }""")
        app.page.wait_for_timeout(1500)
        assert app.page.query_selector("#evil").content_frame().evaluate("window.got") == []
        assert app.saved("windows") == mine and app.disk.saves == []
        assert app.asked("browser_sites_list") == [] and app.page.evaluate("window.__opened") == []


def test_a_new_browser_starts_on_the_homepage() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        assert app.loaded() == [HOME]
        assert app.tab().text_content("#savenote") == ""
