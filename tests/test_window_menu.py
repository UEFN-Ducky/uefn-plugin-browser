"""The header button's list of Browser windows (ui/boot.js), run in Edge on a stand-in app page."""

from __future__ import annotations

from pathlib import Path

import pytest

BOOT = Path(__file__).resolve().parents[1] / "ui" / "boot.js"
OPEN = "plugin:browser:browser~open1"
GONE = "plugin:browser:browser~gone1"

# Stands in for Ducky's page: the plugin host's prefs, the tab opener and the push bus.
FAKE_APP = r"""
window.__prefs = window.__prefs || {};
window.__opened = [];
window.__pushed = [];
window.__activated = [];
window.__duckyPluginHost = { forPlugin: () => ({ prefs: {
  get: () => window.__prefs,
  set: (patch) => Object.assign(window.__prefs, patch),
} }) };
window.__duckyOpenPluginUiTab = (pid, panel, title, opts) => window.__opened.push(opts ? opts.instance : "");
window.__uefnPanelPush = (ev) => window.__pushed.push(ev);
"""

SAVED = r"""
window.__prefs = {
  history: [],
  "win:%(open)s": { at: 2, active: "a", tabs: [
    { id: "a", url: "https://a.com/", title: "A" }, { id: "b", url: "https://b.com/", title: "B" }] },
  "win:%(gone)s": { at: 1, active: "c", tabs: [{ id: "c", url: "https://www.c.com/x", title: "" }] },
  "win:plugin:other:x": { at: 3, tabs: [{ id: "z", url: "https://z.com/" }] },
};
""" % {"open": OPEN, "gone": GONE}

APP_HTML = f"""<!doctype html><body>
<button class="plugin-header-btn" aria-label="Web Browser">globe</button>
<div data-tab-id="{OPEN}" onclick="window.__activated.push(this.dataset.tabId)">Browser</div>
</body>"""


def _page(pw, saved: str, html: str):
    try:
        browser = pw.chromium.launch(channel="msedge")
    except Exception as exc:  # no Edge / browser on this machine
        pytest.skip(f"no browser: {exc}")
    page = browser.new_page()
    page.set_content(html)
    page.add_script_tag(content=saved + FAKE_APP)
    page.add_script_tag(path=str(BOOT))
    return browser, page


def _heads(page) -> list[str]:
    return page.eval_on_selector_all(".browser-win-head", "els => els.map(e => e.textContent)")


def test_the_globe_lists_open_and_closed_windows_with_their_page_tabs() -> None:
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        browser, page = _page(pw, SAVED, APP_HTML)
        page.click(".plugin-header-btn")
        page.wait_for_selector(".browser-win-menu")
        # Open windows first; another plugin's key is never listed.
        assert _heads(page) == ["A2 tabs", "c.comclosed×"]
        assert page.eval_on_selector_all(".browser-win-page", "els => els.map(e => e.textContent)") == ["A", "B", "c.com"]

        # A page of an open window: its tab comes to the front and switches to that page.
        page.click(f'.browser-win-page[data-page="b"]')
        assert page.evaluate("window.__activated") == [OPEN]
        assert {"type": "browser_tab_command", "pane_id": f"{OPEN}::b", "action": "switch", "tab": "b"} in page.evaluate("window.__pushed")
        assert page.query_selector(".browser-win-menu") is None

        # A page of a closed window: it opens again under its own id, on that page.
        page.click(".plugin-header-btn")
        page.click(f'.browser-win-page[data-page="c"]')
        assert page.evaluate("window.__opened") == ["gone1"]
        assert page.evaluate(f"window.__prefs['win:{GONE}'].active") == "c"

        # Forget a closed window; then a new one gets a fresh id.
        page.click(".plugin-header-btn")
        page.click(".browser-win-forget")
        assert page.evaluate(f"window.__prefs['win:{GONE}']") is None
        assert _heads(page) == ["A2 tabs"]
        page.click(".browser-win-new")
        opened = page.evaluate("window.__opened")
        assert len(opened) == 2 and len(opened[1]) == 6 and opened[1].isalnum()

        # Escape closes the list.
        page.click(".plugin-header-btn")
        page.keyboard.press("Escape")
        assert page.query_selector(".browser-win-menu") is None
        browser.close()


def test_with_no_window_yet_the_globe_opens_the_browser_straight_away() -> None:
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        browser, page = _page(pw, "", '<button class="plugin-header-btn" aria-label="Web Browser">globe</button>')
        page.click(".plugin-header-btn")
        assert page.evaluate("window.__opened") == [""]
        assert page.query_selector(".browser-win-menu") is None
        browser.close()
