"""Agents' pages open in tabs of their own behind the person's and show on the chat card; a workflow
brings the person's Browser tab up."""

from __future__ import annotations

import base64
import importlib.util
import sys
import types
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "browser_plugin_background", Path(__file__).resolve().parents[1] / "backend" / "__init__.py"
)
plugin = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(plugin)


MAIN = "plugin:browser:browser"
AGENTS = f"{MAIN}~agents"


def _host(monkeypatch, sites: list[str], locked: str = "", saved: bool = False) -> dict:
    """The person reads a page in their own window. *locked*: how it shows their saved logins (a new
    app). *saved*: the agents' window comes back with a page from before."""
    for name, empty in (("_SEEN_ON", set()), ("_UNSAVED", set()), ("_CHAT_TABS", {}), ("_REFUSED_TABS", set())):
        monkeypatch.setattr(plugin, name, empty)
    monkeypatch.setattr(plugin.time, "sleep", lambda s: None)
    seen: dict = {"rpc": [], "behind": [], "went": [], "new": [], "prefs": {}, "panes": [{"pane_id": f"{MAIN}::t1"}],
                  "state": {"url": "https://old.example/", "title": "Old", "loading": False}}

    def get_state(pid):
        mine = {"locked": locked} if locked and "~privateagent" not in pid else {}
        return {"ok": True, **seen["state"], **mine}

    def panel_rpc(method, params, timeout=0):
        seen["rpc"].append((method, dict(params)))
        tab = MAIN + ("~" + params["instance"] if params.get("instance") else "")
        if not any(p["pane_id"].startswith(tab + "::") for p in seen["panes"]):
            seen["panes"].append({"pane_id": f"{tab}::a1"})
        return {"ok": True, "tab": tab}

    def tab_command(window, action, url="", tab=""):
        seen[action].append((window, url))
        seen["panes"].append({"pane_id": f"{window}::{tab}"})
        return {"ok": True}

    def navigate(pid, url):
        seen["went"].append(pid)
        seen["state"] = {"url": url, "title": "Home / X", "loading": False}
        return {"ok": True}

    overlay = types.SimpleNamespace(
        pick_pane_id=lambda pane_id="", allow_fallback=True: (
            pane_id if "::" in pane_id else f"{pane_id or 'plugin:browser:browser'}::a1"),
        get_state=get_state,
        list_panes=lambda: seen["panes"],
        push_tab_command=tab_command,
        navigate=navigate,
        normalize_url=lambda u: u,
        is_app_ui_url=lambda u: False,
        render_behind=lambda pid, seconds: seen["behind"].append(pid) or {"ok": True},
        agent_sites=lambda: list(sites),
        site_of=lambda u: "x.com",
        sensitive_site=lambda u: False,
        evaluate=lambda pid, js, timeout_s=0: {"ok": True, "value": {}},
        devtools=lambda pid, method, params, timeout_s=0: {"ok": True, "reply": {"data": base64.b64encode(b"png").decode()}},
    )
    captures = types.ModuleType("frontend.ui_web.tool_captures")
    captures.save_capture_for_agents = lambda data, prefix, conv_id: {"ok": True, "path": "C:\\caps\\browser_page_1.png"}
    ui_web = types.ModuleType("frontend.ui_web")
    ui_web.browser_overlay = overlay
    rpc = types.ModuleType("backend.panel.rpc")
    rpc.panel_rpc = panel_rpc
    host = types.ModuleType("frontend.ui_web.plugin_host_api")
    host.prefs_plugin_get = lambda plugin_id: dict(seen["prefs"])
    host.prefs_plugin_set = lambda plugin_id, new: seen["prefs"].update(new) or {"ok": True}
    host.cache_get = lambda plugin_id, key: {"windows": {AGENTS: {"tabs": [{"id": "a1"}]}} if saved else {}}
    push = types.ModuleType("frontend.ui_web.agent_turns.push")
    push.push_ui_event = lambda event: None
    seen["host"] = host
    for name, module in {
        "frontend": types.ModuleType("frontend"), "frontend.ui_web": ui_web,
        "frontend.ui_web.browser_overlay": overlay, "frontend.ui_web.tool_captures": captures,
        "frontend.ui_web.plugin_host_api": host, "frontend.ui_web.agent_turns.push": push,
        "frontend.ui_web.agent_turns": types.ModuleType("frontend.ui_web.agent_turns"),
        "backend": types.ModuleType("backend"), "backend.panel": types.ModuleType("backend.panel"),
        "backend.panel.rpc": rpc,
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    return seen


def test_an_agents_page_opens_behind_and_shows_on_the_card(monkeypatch) -> None:
    seen = _host(monkeypatch, ["x.com"])
    out = plugin.open_page("https://x.com/home", conv_id="c1", preview=True)
    assert seen["rpc"] == [("open_plugin_panel", {"plugin_id": "browser", "panel_id": "browser",
                                                  "title": "Browser", "background": True, "instance": "agents"})]
    # A tab of the agent's own, on for agents; the person's stays as it is.
    assert out["pane_id"] == f"{AGENTS}::a1" and seen["went"] == [f"{AGENTS}::a1"]
    assert seen["prefs"] == {"agentsOn": f"{AGENTS}::a1"}
    assert seen["behind"]  # the page keeps drawing while its tab is off screen
    view = out["chat_view"]
    assert view["title"] == "Home / X · x.com"
    assert view["media"] == ["C:\\caps\\browser_page_1.png"]
    assert view["open"] == {"panel": "browser", "label": "Open in Browser"}


def test_locked_logins_open_the_page_privately_behind_the_persons_tab(monkeypatch) -> None:
    seen = _host(monkeypatch, ["x.com"], locked="locked")
    out = plugin.open_page("https://x.com/home", conv_id="c1", preview=True)
    assert out["ok"] and out["pane_id"] == "plugin:browser:browser~privateagent::a1"
    assert out["note"] == "The person's saved logins are locked, so this page is private."
    assert [p.get("instance") for _, p in seen["rpc"]] == ["agents", "privateagent"]
    assert seen["prefs"]["agentsOn"] == f"{MAIN}~privateagent::a1"
    assert all(p["background"] for _, p in seen["rpc"])  # never pulled in front of the person
    assert out["chat_view"]["media"] == ["C:\\caps\\browser_page_1.png"]


def test_each_chat_keeps_a_tab_of_its_own(monkeypatch) -> None:
    seen = _host(monkeypatch, ["x.com"])
    first = plugin.open_page("https://x.com/home", conv_id="c1")
    assert "note" not in first and len(seen["rpc"]) == 1
    assert plugin.open_page("https://x.com/next", conv_id="c1")["pane_id"] == first["pane_id"]
    other = plugin.open_page("https://x.com/home", conv_id="c2")["pane_id"]
    assert other.startswith(f"{AGENTS}::a") and other != first["pane_id"] and seen["new"] == [(AGENTS, "about:blank")]
    assert seen["prefs"]["agentsOn"] == f"{first['pane_id']},{other}"
    # Without a pane_id a tool means the chat's own tab, not the one the person looks at.
    assert plugin._agent_page("", "c1") == (first["pane_id"], "")
    assert plugin._agent_page("", "c2") == (other, "")


def test_a_page_that_came_back_in_the_agents_window_is_left_alone(monkeypatch) -> None:
    seen = _host(monkeypatch, ["x.com"], saved=True)
    out = plugin.open_page("https://x.com/home", conv_id="c1")
    assert out["pane_id"] != f"{AGENTS}::a1" and seen["went"] == [out["pane_id"]]
    assert seen["prefs"]["agentsOn"] == out["pane_id"]


def test_a_new_tab_is_the_agents_too(monkeypatch) -> None:
    seen = _host(monkeypatch, ["x.com"])
    first = plugin.new_tab("https://x.com/home", conv_id="c1")
    second = plugin.new_tab("https://x.com/next", conv_id="c1")
    assert first["pane_id"] == f"{AGENTS}::a1" and seen["went"] == [f"{AGENTS}::a1"]
    assert seen["new"] == [(AGENTS, "https://x.com/next")]
    assert seen["prefs"]["agentsOn"] == f"{first['pane_id']},{second['pane_id']}"


def test_the_person_turns_an_agents_tab_off(monkeypatch) -> None:
    seen = _host(monkeypatch, ["x.com"])
    first = plugin.open_page("https://x.com/home", conv_id="c1")["pane_id"]
    assert plugin._agent_page(first, "c1") == (first, "")
    seen["prefs"]["agentsOn"] = ""
    assert "turned agents off for this tab" in plugin._agent_page("", "c1")[1]
    assert plugin.open_page("https://x.com/home", conv_id="c1")["pane_id"] != first


def test_a_tab_that_could_not_be_saved_is_still_the_agents(monkeypatch) -> None:
    seen = _host(monkeypatch, ["x.com"])

    def locked(plugin_id, new):
        raise RuntimeError("Waiting for this account's data key.")

    seen["host"].prefs_plugin_set = locked
    pane = plugin.open_page("https://x.com/home", conv_id="c1")["pane_id"]
    assert plugin._agent_page("", "c1") == (pane, "")


def test_no_picture_of_a_site_agents_may_not_use(monkeypatch) -> None:
    _host(monkeypatch, [])
    out = plugin.open_page("https://x.com/home", conv_id="c1", preview=True)
    assert out["ok"] and "media" not in out["chat_view"]


def test_a_workflow_brings_the_browser_tab_up(monkeypatch) -> None:
    seen = _host(monkeypatch, [])
    out = plugin._open_node({"inputs": {"url": "https://x.com/"}})
    assert out["ok"] and "chat_view" not in out
    assert seen["rpc"][0][1].get("background") is None
    assert seen["behind"] == []
    # It is the person's page: no agent uses it without asking.
    assert out["pane_id"] == f"{MAIN}::a1" and seen["prefs"] == {}
