"""The Browser page puts back a page the app hid by mistake, run in Edge against a fake Ducky
host bridge.

Dec 10 2026: another plugin panel showing (a title-bar plugin menu too) hid the Browser tab's
page, and the app pinned it again only a minute later."""

from __future__ import annotations

from pathlib import Path

import pytest

PAGE = Path(__file__).resolve().parents[1] / "ui" / "index.html"

# Stands in for Ducky: answers the page's bridge calls and records them. `__state` is what the
# app says of the page on screen (browser.state).
FAKE_HOST = r"""
window.__calls = [];
window.__state = { ok: true, visible: true, hidden_why: "" };
window.parent = { postMessage(msg) {
  if (!msg || !msg.method) return;
  window.__calls.push({ method: msg.method, params: msg.params });
  const p = msg.params || {};
  let result = { ok: true };
  if (msg.method === "browser.tabs") result = { ok: true, panes: [] };
  if (msg.method === "browser.open") result = { ok: true, pane_id: "B::" + p.tab, url: p.url, ready: true, title: "" };
  if (msg.method === "browser.state") result = window.__state;
  if (msg.method === "prefs.get") result = { value: null };
  setTimeout(() => window.postMessage({ channel: msg.channel, id: msg.id, ok: true, result }, "*"), 0);
} };
"""
# A heal: the tab asked for again with no address (a first open always has one).
HEALS = "window.__calls.filter(c => c.method === 'browser.open' && c.params.url === '').length"


def _says(page, state: str) -> None:
    page.evaluate(f"window.__state = {state}; window.__calls.length = 0")


def test_a_page_hidden_by_mistake_is_asked_for_again() -> None:
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="msedge")
        except Exception as exc:  # no Edge / browser on this machine
            pytest.skip(f"no browser: {exc}")
        page = browser.new_page()
        page.add_init_script(FAKE_HOST)
        page.goto(PAGE.as_uri())
        page.wait_for_function("document.querySelectorAll('.ptab').length === 1")
        tab = page.evaluate("window.__calls.find(c => c.method === 'browser.open').params.tab")

        # On screen: the app is asked how the page is, and nothing else happens.
        page.wait_for_function("window.__calls.some(c => c.method === 'browser.state')")
        assert page.evaluate(HEALS) == 0

        # Hidden with no reason of the app's own (another plugin panel showed): put back.
        _says(page, '{ ok: true, visible: false, hidden_why: "hidden" }')
        page.wait_for_function(f"{HEALS} >= 1")
        healed = page.evaluate("window.__calls.find(c => c.method === 'browser.open')")
        assert healed["params"] == {"tab": tab, "url": ""}

        # The app's own hides are its to undo: Ducky UI over the page, the tab off screen.
        for why in ("covered_by div.sandbox-apps-menu", "ui_cover 1", "tab_off_screen",
                    "another pane shown (plugin:browser:browser#2::t1)"):
            _says(page, f'{{ ok: true, visible: false, hidden_why: "{why}" }}')
            page.wait_for_function("window.__calls.filter(c => c.method === 'browser.state').length >= 2")
            assert page.evaluate(HEALS) == 0, why

        # A closed page (no pane) is not a hidden one.
        _says(page, '{ ok: false, error: "pane not open" }')
        page.wait_for_function("window.__calls.filter(c => c.method === 'browser.state').length >= 2")
        assert page.evaluate(HEALS) == 0

        # The Browser tab itself off screen: nothing is asked at all.
        page.evaluate("window.postMessage({channel: 'uefn-plugin-ui', event: {type: 'panel.visibility', visible: false}}, '*')")
        page.wait_for_timeout(100)
        _says(page, '{ ok: true, visible: false, hidden_why: "hidden" }')
        page.wait_for_timeout(4500)
        assert page.evaluate("window.__calls.filter(c => c.method === 'browser.state').length") == 0
        assert page.evaluate(HEALS) == 0

        # Back on screen and still hidden for no reason: put back.
        page.evaluate("window.postMessage({channel: 'uefn-plugin-ui', event: {type: 'panel.visibility', visible: true}}, '*')")
        page.wait_for_function(f"{HEALS} >= 1")
        browser.close()
