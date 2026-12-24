"""The person's switches that keep agents out of a page tab or a whole Browser window, and the
secret Ducky's window asks of an agent's call."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import types
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from fake_app import MAIN, ducky

_SPEC = importlib.util.spec_from_file_location(
    "browser_plugin_agents_off", Path(__file__).resolve().parents[1] / "backend" / "__init__.py"
)
plugin = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(plugin)

T1, T2, OTHER = f"{MAIN}::t1", f"{MAIN}::t2", f"{MAIN}~work::t3"


def _app(monkeypatch, off: str, shown: str = T1) -> types.SimpleNamespace:
    """A Browser with two windows, every site allowed, and agents turned off for *off*."""
    done: list[tuple] = []
    panes = [{"pane_id": p, "url": f"https://site.example/{p[-2:]}", "title": p[-2:], "agents": True} for p in (T1, T2, OTHER)]
    overlay = types.SimpleNamespace(
        done=done,
        list_panes=lambda: panes,
        pick_pane_id=lambda pid="", allow_fallback=True: pid or shown,
        get_state=lambda pid: next((p for p in panes if p["pane_id"] == pid), {}),
        cdp_info=lambda: {},
        normalize_url=lambda u: u,
        is_app_ui_url=lambda u: False,
        navigate=lambda pid, url: done.append(("navigate", pid)) or {"ok": True},
        command=lambda pid, command: done.append((command, pid)) or {"ok": True},
        site_security_info=lambda pid: done.append(("security", pid)) or {"ok": True},
        push_tab_command=lambda app, action, **data: done.append((action, app)) or {"ok": True},
    )
    api = types.ModuleType("backend.plugin_api")
    api.browser_overlay = overlay
    api.prefs_plugin_get = lambda plugin_id: {"agentsOff": off}
    api.panel_rpc = lambda method, params, timeout: {"tab": MAIN + ("~" + params["instance"] if "instance" in params else "")}
    monkeypatch.setitem(sys.modules, "backend", types.ModuleType("backend"))
    monkeypatch.setitem(sys.modules, "backend.plugin_api", api)
    return overlay


def test_a_tab_turned_off_tells_nothing_and_nothing_works_on_it(monkeypatch) -> None:
    overlay = _app(monkeypatch, off=T1)
    listed = plugin.tabs_info()
    assert listed["tabs"][0] == {"pane_id": T1, "agents_off": "tab", "active": True}
    assert listed["tabs"][1]["url"] == "https://site.example/t2"
    assert plugin.status_info()["panes"][0] == {"pane_id": T1, "agents_off": "tab"}
    for out in (
        plugin.navigate_page("https://x.com", T1), plugin.run_command("back", T1), plugin.run_command("back"),
        plugin.site_security(T1), plugin.site_security(), plugin.switch_tab(T1), plugin.close_tab(T1),
        plugin.look_page(pane_id=T1, conv_id="c"), plugin.press_page("Enter", conv_id="c"),
    ):
        assert out["ok"] is False and "turned agents off for this page tab" in out["error"]
    assert overlay.done == []
    assert plugin._agent_page(T2, "c") == (T2, "")


def test_a_window_turned_off_covers_all_its_tabs(monkeypatch) -> None:
    _app(monkeypatch, off=MAIN)
    listed = plugin.tabs_info()
    assert [t.get("agents_off", "") for t in listed["tabs"]] == ["window", "window", ""]
    assert listed["windows"] == [
        {"window": MAIN, "agents": False, "tabs": [T1, T2]},
        {"window": f"{MAIN}~work", "agents": True, "tabs": [OTHER]},
    ]
    assert "Browser window" in plugin._agent_page(T2, "c")[1]
    assert plugin._agent_page(OTHER, "c") == (OTHER, "")


@pytest.mark.parametrize("off", [T1, MAIN])
def test_an_agent_opens_its_page_in_another_window(monkeypatch, off: str) -> None:
    overlay = _app(monkeypatch, off=off)
    overlay.pick_pane_id = lambda pid="", allow_fallback=True: {"": T1, MAIN: T1, f"{MAIN}~agents": f"{MAIN}~agents::a1"}.get(pid, pid)
    out = plugin.open_page("https://x.com/")
    assert out["ok"] and out["pane_id"] == f"{MAIN}~agents::a1"
    assert plugin.navigate_page("https://x.com/")["ok"]
    assert overlay.done == [("navigate", f"{MAIN}~agents::a1")] * 2


def test_the_agents_own_window_can_be_turned_off_too(monkeypatch) -> None:
    overlay = _app(monkeypatch, off=f"{MAIN},{MAIN}~agents")
    overlay.pick_pane_id = lambda pid="", allow_fallback=True: {"": T1, MAIN: T1, f"{MAIN}~agents": f"{MAIN}~agents::a1"}.get(pid, pid)
    out = plugin.open_page("https://x.com/")
    assert out["ok"] is False and "turned agents off" in out["error"] and overlay.done == []


def test_a_list_that_cannot_be_read_lets_no_agent_in(monkeypatch) -> None:
    _app(monkeypatch, off="")

    def broken(plugin_id):
        raise OSError("locked")

    sys.modules["backend.plugin_api"].prefs_plugin_get = broken
    with pytest.raises(OSError):
        plugin._agent_page(T1, "c")


def _window(monkeypatch, answer):
    """Ducky's window for `_app_call`: `answer(request)`."""
    names = ("backend", "backend.uefn_plugins", "backend.uefn_plugins.plugin_host")
    for name in names:
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    api = types.ModuleType("backend.plugin_api")
    api.PANEL_LISTENER_PORT = 4200
    events = types.ModuleType("backend.uefn_plugins.plugin_host.events")
    events.local_secret_headers = lambda: {"X-Ducky-Local-Secret": "s3cret"}
    monkeypatch.setitem(sys.modules, "backend.plugin_api", api)
    monkeypatch.setitem(sys.modules, "backend.uefn_plugins.plugin_host.events", events)
    monkeypatch.setattr(urllib.request, "urlopen", lambda request, timeout: answer(request))


def test_an_agents_call_carries_the_local_secret(monkeypatch) -> None:
    sent: list[urllib.request.Request] = []

    def answer(request):
        sent.append(request)
        return io.BytesIO(json.dumps({"result": {"ok": True, "tabs": []}}).encode())

    _window(monkeypatch, answer)
    assert plugin._app_call("tabs", {}) == {"ok": True, "tabs": []}
    assert sent[0].get_header("X-ducky-local-secret") == "s3cret"

    # An app from before the secret: nothing extra is sent.
    monkeypatch.setitem(sys.modules, "backend.uefn_plugins.plugin_host.events", None)
    assert plugin._app_call("tabs", {})["ok"]
    assert sent[1].get_header("X-ducky-local-secret") is None


def test_a_refused_call_does_not_say_ducky_is_closed(monkeypatch) -> None:
    def refuse(request):
        raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, io.BytesIO(b"{}"))

    _window(monkeypatch, refuse)
    error = plugin._app_call("tabs", {})["error"]
    assert "401" in error and "Is Ducky open" not in error
    # Dec 24 2026: it said to update both, with the newest of both; an old Ducky had the port.
    assert "another UEFN Ducky" in error and "pdate both" not in error


# ── The switches themselves ──


def _off(app) -> str:
    return json.loads(app.disk.rows["me"]["prefs"]).get("agentsOff", "")


def test_the_tab_switch_is_saved_and_shown(monkeypatch) -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab = app.tab()
        pane = f"{MAIN}::{app.calls('browser.open')[0]['tab']}"
        tab.click("#agents")
        app.wait_saved(lambda: _off(app) == pane)
        tab.wait_for_function("document.querySelector('.ptab.agents-off') && document.getElementById('agents').classList.contains('off')")

        # Still off tomorrow: the page tab comes back under the id the switch was saved for.
        app.wait_saved(lambda: any(t["id"] == pane.split("::")[1] for w in app.saved("windows").get("windows", {}).values()
                                   for t in w["tabs"]), "the page tab")
        app.restart()
        app.wait_strip(["*UEFNDUCKY"])
        assert f"{MAIN}::{app.calls('browser.open')[0]['tab']}" == pane
        app.tab().wait_for_function("document.getElementById('agents').classList.contains('off')")
        app.tab().click("#agents")
        app.wait_saved(lambda: _off(app) == "")


def test_the_window_switch_covers_every_tab_and_only_that_window() -> None:
    other = MAIN + "~work"
    with ducky(tabs=(MAIN, other)) as app:
        app.wait_strip(["*UEFNDUCKY"])
        app.wait_strip(["*UEFNDUCKY"], other)
        tab = app.tab()
        tab.click("#newtab")
        tab.click("#agents-window")
        app.wait_saved(lambda: _off(app) == MAIN)
        tab.wait_for_function("document.querySelectorAll('.ptab.agents-off').length === 2")
        assert tab.evaluate("document.getElementById('agents').disabled")
        assert tab.inner_text("#agents-window").strip() == "Agents off"
        assert app.tab(other).evaluate("document.querySelectorAll('.ptab.agents-off').length") == 0

        # The other window's own choice keeps this one's.
        app.tab(other).click("#agents-window")
        app.wait_saved(lambda: set(_off(app).split(",")) == {MAIN, other})


def test_a_page_opened_from_a_tab_that_is_off_is_off_too_until_it_closes() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab = app.tab()
        pane = f"{MAIN}::{app.calls('browser.open')[0]['tab']}"
        tab.click("#agents")
        app.wait_saved(lambda: _off(app) == pane)
        app.push({"type": "browser_pane_new_window", "pane_id": pane, "url": "https://mail.example/"})
        app.wait_saved(lambda: len(_off(app).split(",")) == 2)
        tab.click(".ptab.is-active .ptab-close")
        app.wait_saved(lambda: _off(app) == pane)


def test_a_choice_that_was_not_saved_is_not_shown_as_made() -> None:
    with ducky(refusals=True) as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab = app.tab()
        app.page.evaluate("() => { window.__answers['prefs.get'] = Promise.reject(new Error('locked')); }")
        tab.click("#agents")
        tab.wait_for_function("document.getElementById('savenote').textContent.startsWith(\"The agent switch couldn't be saved\")")
        assert not tab.evaluate("document.getElementById('agents').classList.contains('off')")
