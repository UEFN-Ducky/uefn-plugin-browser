"""The Browser page's tab strip, run in Edge against a fake Ducky host bridge."""

from __future__ import annotations

from pathlib import Path

import pytest

PAGE = Path(__file__).resolve().parents[1] / "ui" / "index.html"

# Stands in for Ducky: answers the page's bridge calls and records them.
FAKE_HOST = r"""
window.__calls = [];
window.__prefs = window.__prefs || {};
window.parent = { postMessage(msg) {
  if (msg && msg.channel === "browser-plugin-boot") window.__calls.push({ method: msg.type, params: {} });
  if (!msg || !msg.method) return;
  window.__calls.push({ method: msg.method, params: msg.params });
  const p = msg.params || {};
  let result = { ok: true };
  if (msg.method === "browser.tabs") result = { ok: true, tab: "B", panes: [] };
  if (msg.method === "browser.open") result = { ok: true, pane_id: "B::" + p.tab, url: p.url, ready: true, title: "" };
  if (msg.method === "prefs.get") result = { value: p.id in window.__prefs ? window.__prefs[p.id] : null };
  if (msg.method === "prefs.set") window.__prefs[p.id] = p.value;
  setTimeout(() => window.postMessage({ channel: msg.channel, id: msg.id, ok: true, result }, "*"), 0);
} };
"""


def _tabs(page) -> list[str]:
    return page.eval_on_selector_all(".ptab", "els => els.map(e => e.className.includes('is-active') ? '*' : '-')")


def _launch(pw):
    try:
        return pw.chromium.launch(channel="msedge")
    except Exception as exc:  # no Edge / browser on this machine
        pytest.skip(f"no browser: {exc}")


def _opened(page) -> list[str]:
    return [c["params"]["tab"] for c in page.evaluate("window.__calls")
            if c["method"] == "browser.open" and c["params"].get("url")]


def test_a_reopened_window_brings_back_its_tabs_and_loads_only_the_one_shown() -> None:
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        browser = _launch(pw)
        page = browser.new_page()
        page.add_init_script("window.__prefs = {'win:B': {active: 'p2', tabs: ["
                             "{id: 'p1', url: 'https://a.com/', title: 'A'}, {id: 'p2', url: 'https://b.com/', title: 'B'}]}};")
        page.add_init_script(FAKE_HOST)
        page.goto(PAGE.as_uri())
        page.wait_for_function("document.querySelectorAll('.ptab').length === 2")
        assert _tabs(page) == ["-", "*"]
        assert page.eval_on_selector_all(".ptab-title", "els => els.map(e => e.textContent)") == ["A", "B"]
        page.wait_for_function("window.__calls.some(c => c.method === 'browser.open')")
        assert _opened(page) == ["p2"]  # the tab left asleep makes no page until it is shown

        page.click(".ptab >> nth=0")
        page.wait_for_function("window.__calls.filter(c => c.method === 'browser.open' && c.params.url).length === 2")
        assert _opened(page) == ["p2", "p1"]
        assert [c["params"]["url"] for c in page.evaluate("window.__calls")
                if c["method"] == "browser.open" and c["params"]["tab"] == "p1"] == ["https://a.com/"]

        # Every change is saved under the window; closing its last page forgets it.
        page.wait_for_function("window.__prefs['win:B'] && window.__prefs['win:B'].active === 'p1'")
        page.click(".ptab.is-active .ptab-close")
        page.wait_for_function("window.__prefs['win:B'].tabs.length === 1")
        page.click(".ptab.is-active .ptab-close")
        page.wait_for_function("window.__prefs['win:B'] === null")
        browser.close()


def test_the_shield_shows_blocked_count_and_turns_blocking_off_per_site() -> None:
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        browser = _launch(pw)
        page = browser.new_page()
        page.add_init_script("window.__prefs = {shieldOff: ['news.com']};")
        page.add_init_script(FAKE_HOST)
        page.goto(PAGE.as_uri())
        # The saved sites reach the launcher at start.
        page.wait_for_function("window.__calls.some(c => c.method === 'browser.command' && c.params.command === 'shield'"
                               " && c.params.off.join() === 'news.com')")
        page.wait_for_function("window.__calls.some(c => c.method === 'browser.open')")
        tab = next(c["params"]["tab"] for c in page.evaluate("window.__calls") if c["method"] == "browser.open")

        def state(url: str, blocked: int) -> None:
            page.evaluate("([t, u, b]) => window.postMessage({channel: 'uefn-plugin-ui', event: {type: 'browser_pane_state',"
                          " pane_id: 'B::' + t, url: u, ready: true, blocked: b}}, '*')", [tab, url, blocked])

        # An app without the blocker sends no count: the button stays hidden.
        state("https://www.news.com/", None)
        shown = "getComputedStyle(document.getElementById('shield')).display !== 'none'"
        page.wait_for_function(f"!({shown})")
        state("https://www.news.com/story", 3)
        page.wait_for_function(shown)
        page.wait_for_function("document.getElementById('shield').classList.contains('off')")
        state("https://shop.com/", 5)
        page.wait_for_function("!document.getElementById('shield').classList.contains('off')"
                               " && document.getElementById('shield-count').textContent === '5'")

        page.click("#shield")
        page.wait_for_function("(window.__prefs.shieldOff || []).join() === 'news.com,shop.com'")
        page.wait_for_function("window.__calls.some(c => c.method === 'browser.command' && c.params.command === 'reload')")
        sent = [c["params"]["off"] for c in page.evaluate("window.__calls")
                if c["method"] == "browser.command" and c["params"]["command"] == "shield"]
        assert sent[-1] == ["news.com", "shop.com"]
        browser.close()


def test_page_tabs_open_switch_close_and_follow_agents() -> None:
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        browser = _launch(pw)
        page = browser.new_page()
        page.add_init_script(FAKE_HOST)
        page.goto(PAGE.as_uri())
        page.wait_for_function("document.querySelectorAll('.ptab').length === 1")
        assert _tabs(page) == ["*"]

        page.click("#newtab")
        page.wait_for_function("document.querySelectorAll('.ptab').length === 2")
        assert _tabs(page) == ["-", "*"]
        opened = [c["params"]["tab"] for c in page.evaluate("window.__calls") if c["method"] == "browser.open"]
        assert len(set(opened)) == 2
        # The tab left behind is hidden on the host; the new one is pinned visible.
        bounds = [c["params"] for c in page.evaluate("window.__calls") if c["method"] == "browser.bounds"]
        assert any(b["tab"] == opened[0] and b["visible"] is False for b in bounds)
        page.wait_for_function(
            f"window.__calls.some(c => c.method === 'browser.bounds' && c.params.tab === '{opened[1]}'"
            " && c.params.visible)")

        page.click(".ptab >> nth=0")
        assert _tabs(page) == ["*", "-"]

        # An agent's browser_new_tab / browser_close_tab arrive as tab commands.
        page.evaluate("window.postMessage({channel: 'uefn-plugin-ui', event: {type: 'browser_tab_command',"
                      " action: 'new', tab: 'agent1', url: 'https://x.com'}}, '*')")
        page.wait_for_function("document.querySelectorAll('.ptab').length === 3")
        assert _tabs(page) == ["-", "-", "*"]
        page.evaluate("window.postMessage({channel: 'uefn-plugin-ui', event: {type: 'browser_tab_command',"
                      " action: 'close', tab: 'agent1'}}, '*')")
        page.wait_for_function("document.querySelectorAll('.ptab').length === 2")
        assert any(c["method"] == "browser.close" and c["params"]["tab"] == "agent1"
                   for c in page.evaluate("window.__calls"))

        # A popup from a page opens as a page tab here, not a new Ducky tab.
        page.evaluate("window.postMessage({channel: 'uefn-plugin-ui', event: {type: 'browser_pane_new_window',"
                      " pane_id: 'B::x', url: 'https://example.com'}}, '*')")
        page.wait_for_function("document.querySelectorAll('.ptab').length === 3")

        # The host's snapshot stands in for the page while Ducky UI covers it.
        page.evaluate("window.postMessage({channel: 'uefn-plugin-ui', event: {type: 'browser_pane_snapshot',"
                      " data: 'data:image/gif;base64,R0lGODlhAQABAAAAACw='}}, '*')")
        page.wait_for_function("document.getElementById('snap').classList.contains('is-on')")
        page.evaluate("window.postMessage({channel: 'uefn-plugin-ui', event: {type: 'browser_pane_snapshot',"
                      " data: ''}}, '*')")
        page.wait_for_function("!document.getElementById('snap').classList.contains('is-on')")

        # Closing the last tab asks shell.boot to close the Browser editor tab.
        for _ in range(3):
            page.click(".ptab.is-active .ptab-close")
        page.wait_for_function("document.querySelectorAll('.ptab').length === 0")
        assert [c for c in page.evaluate("window.__calls") if c["method"] == "close-editor-tab"]
        browser.close()
