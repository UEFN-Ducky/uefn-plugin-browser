"""Typing in the address bar keeps the page up, run in Edge against a fake Ducky host bridge.

Dec 11 2026: focusing the address bar hid the whole page so its suggestion list could show.
An app that cuts popups out of the page (its browser.bounds answers holes: true) gets the
list as a hole instead; an older app still gets the page hidden."""

from __future__ import annotations

from pathlib import Path

import pytest

PAGE = Path(__file__).resolve().parents[1] / "ui" / "index.html"

FAKE_HOST = r"""
window.__calls = [];
window.parent = { postMessage(msg) {
  if (!msg || !msg.method) return;
  window.__calls.push({ method: msg.method, params: msg.params });
  const p = msg.params || {};
  let result = { ok: true };
  if (msg.method === "browser.tabs") result = { ok: true, panes: [] };
  if (msg.method === "browser.open") result = { ok: true, pane_id: "B::" + p.tab, url: p.url, ready: true, title: "" };
  if (msg.method === "browser.state") result = { ok: true, visible: true, hidden_why: "" };
  if (msg.method === "browser.bounds") result = { ok: true, holes: HOLES };
  if (msg.method === "prefs.get") result = { value: null };
  setTimeout(() => window.postMessage({ channel: msg.channel, id: msg.id, ok: true, result }, "*"), 0);
} };
"""
LAST_BOUNDS = "window.__calls.filter(c => c.method === 'browser.bounds').at(-1).params"


def _bounds_after_focus(holes: bool) -> dict:
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="msedge")
        except Exception as exc:  # no Edge / browser on this machine
            pytest.skip(f"no browser: {exc}")
        page = browser.new_page()
        page.add_init_script(FAKE_HOST.replace("HOLES", "true" if holes else "undefined"))
        page.goto(PAGE.as_uri())
        page.wait_for_function("window.__calls.some(c => c.method === 'browser.bounds')")
        page.wait_for_timeout(300)
        page.focus("#url")
        page.wait_for_function("document.querySelector('#suggest').classList.contains('is-open')")
        page.wait_for_timeout(400)
        out = page.evaluate(LAST_BOUNDS)
        browser.close()
        return out


def test_the_address_bar_list_is_a_hole_and_the_page_stays() -> None:
    sent = _bounds_after_focus(holes=True)
    assert sent["visible"] is True
    assert len(sent["holes"]) == 1 and sent["holes"][0]["height"] > 0


def test_an_older_app_still_gets_the_page_hidden() -> None:
    sent = _bounds_after_focus(holes=False)
    assert sent["visible"] is False
    assert sent["holes"] == []
