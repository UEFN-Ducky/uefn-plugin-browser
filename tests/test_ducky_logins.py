"""Logins the person saves for their duckies: the settings section, and the tools that use one."""

from __future__ import annotations

import sys
import types

import pytest
from fake_app import MAIN, ducky
from test_agents_off import plugin
from test_login_settings import SIGNED_IN, _answer, _mount, _parts, _text, _wait_text

X = {"id": "a1", "site": "x.com", "user": "pond_ducky"}
MAIL = {"id": "a2", "site": "linkedin.com", "user": "duck@pond.example"}


def test_the_person_adds_and_removes_a_login_without_typing_it_here() -> None:
    with ducky(tabs=(), api={"browser_pane_logins": SIGNED_IN, "ducky_logins": {"ok": True, "accounts": []}}) as app:
        _mount(app)
        assert "None yet." in _text(app, "ducky-logins")
        assert app.page.locator('#mnt [data-part="ducky-logins"] input[type=password]').count() == 0
        box = '#mnt [data-part="ducky-logins"] input'
        app.page.fill(box, "somewhere.example")
        app.page.press(box, "Enter")
        assert "address of that site's login page" in app.page.evaluate("window.__said.at(-1)")
        _answer(app, "ducky_logins", {"ok": True, "accounts": [X]})
        app.page.fill(box, "www.X.com")
        app.page.click("text=Add a login")
        _wait_text(app, "ducky-logins", "x.com, pond_ducky")
        _answer(app, "ducky_logins", {"ok": True, "accounts": []})
        app.page.click('#mnt [data-part="ducky-logins"] .browser-settings-site button')
        _wait_text(app, "ducky-logins", "None yet.")
        assert app.asked("ducky_logins") == [
            ["accounts"], ["account_add", "https://x.com/i/flow/login"], ["accounts"], ["account_remove", "a1"], ["accounts"]]


def test_an_app_without_ducky_logins_shows_no_section() -> None:
    with ducky(tabs=(), api={"browser_pane_logins": SIGNED_IN}) as app:
        _mount(app)
        assert "ducky-logins" not in _parts(app) and "logins" in _parts(app)


@pytest.fixture
def app(monkeypatch) -> types.SimpleNamespace:
    """Ducky's window with two saved logins; `signed` is what it was asked to sign in."""
    overlay = types.SimpleNamespace(
        signed=[], saved_logins=lambda: {"ok": True, "accounts": [X, MAIL]},
        pick_pane_id=lambda pid="", allow_fallback=True: pid,
        sign_in=lambda pid, login: overlay.signed.append((pid, login)) or {"ok": True, "result": "signed_in"},
    )
    api = types.ModuleType("backend.plugin_api")
    api.browser_overlay = overlay
    api.prefs_plugin_get = lambda plugin_id: {"agentsOff": f"{MAIN}~work"}
    monkeypatch.setitem(sys.modules, "backend", types.ModuleType("backend"))
    monkeypatch.setitem(sys.modules, "backend.plugin_api", api)
    monkeypatch.setattr(plugin, "_open_tab", lambda front, instance="": (f"{MAIN}~{instance}::t1", ""))
    monkeypatch.setattr(plugin, "_card", lambda pid, *a: {})
    return overlay


@pytest.mark.parametrize("login", ["a1", "x.com", "www.X.com", "pond_ducky"])
def test_a_ducky_signs_in_in_a_window_of_its_own(app, login: str) -> None:
    out = plugin.sign_in(login)
    assert out["ok"] and out["pane_id"] == f"{MAIN}~privateagent::t1" and out["pane_id"] in out["next"]
    assert app.signed == [(f"{MAIN}~privateagent::t1", "a1")]


def test_a_login_that_is_not_there_or_a_window_that_is_off(app) -> None:
    out = plugin.sign_in("reddit.com")
    assert out["ok"] is False and out["accounts"] == [X, MAIL]
    assert plugin.sign_in("")["ok"] is False
    assert "turned agents off" in plugin.sign_in("a1", pane_id=f"{MAIN}~work::t3")["error"]
    app.saved_logins = lambda: {"ok": True, "accounts": [X, X | {"id": "a3", "user": "other"}]}
    assert "use an id" in plugin.sign_in("x.com")["error"]
    assert app.signed == []


def test_an_older_app_says_to_update(app) -> None:
    del app.saved_logins
    assert "newer UEFN Ducky" in plugin.sign_in("x.com")["error"]
