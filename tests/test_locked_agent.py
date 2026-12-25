"""While the person's saved logins are locked, agents work in a private window and never wait
for them (unlocking takes Windows Hello at the PC)."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "browser_plugin_locked", Path(__file__).resolve().parents[1] / "backend" / "__init__.py"
)
plugin = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(plugin)

MAIN = "plugin:browser:browser"
PRIVATE = f"{MAIN}~privateagent"


def _app(monkeypatch, locked: str | None, listed: bool = False, private_opens: bool = True) -> dict:
    """A Ducky whose Browser window shows its logins *locked* (None: an app older than the lock).
    *listed*: the locked page is already open, so the pane list shows it."""
    for name, empty in (("_SEEN_ON", set()), ("_UNSAVED", set()), ("_CHAT_TABS", {})):
        monkeypatch.setattr(plugin, name, empty)
    seen: dict = {"rpc": [], "went": []}

    def state(pid: str) -> dict:
        row = {"ok": True, "url": "https://example.org/", "title": "Example", "loading": False}
        if locked is not None:
            row["locked"] = "" if pid.startswith(PRIVATE) else locked
            row["private"] = pid.startswith(PRIVATE)
        return row

    def rows() -> list[dict]:
        return [{"pane_id": f"{MAIN}::a1", **state(f"{MAIN}::a1")}] if listed else []

    def rpc(method, params, timeout=0):
        seen["rpc"].append((method, dict(params)))
        if params.get("instance") == "privateagent" and not private_opens:
            return {"ok": False, "error": "unknown panel"}
        return {"ok": True, "tab": MAIN + ("~" + params["instance"] if params.get("instance") else "")}

    def navigate(pid, url):
        seen["went"].append((pid, url))
        return {"ok": True}

    overlay = types.SimpleNamespace(
        pick_pane_id=lambda pane_id="", allow_fallback=True: f"{pane_id or MAIN}::a1" if "::" not in pane_id else pane_id,
        get_state=state,
        list_panes=rows,
        navigate=navigate,
        normalize_url=lambda u: u,
        is_app_ui_url=lambda u: False,
        render_behind=lambda pid, seconds: {"ok": True},
    )
    ui_web = types.ModuleType("frontend.ui_web")
    ui_web.browser_overlay = overlay
    panel_rpc = types.ModuleType("backend.panel.rpc")
    panel_rpc.panel_rpc = rpc
    host = types.ModuleType("frontend.ui_web.plugin_host_api")
    host.cache_get = lambda plugin_id, key: {}
    for name, module in {
        "frontend": types.ModuleType("frontend"), "frontend.ui_web": ui_web,
        "frontend.ui_web.browser_overlay": overlay, "frontend.ui_web.plugin_host_api": host,
        "backend": types.ModuleType("backend"), "backend.panel": types.ModuleType("backend.panel"),
        "backend.panel.rpc": panel_rpc,
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    seen["overlay"] = overlay
    return seen


@pytest.mark.parametrize("locked", ["locked", "unlocking", "gone", "blocked", "busy"])
def test_a_locked_browser_sends_the_agent_to_a_private_window(monkeypatch, locked: str) -> None:
    seen = _app(monkeypatch, locked)
    out = plugin.open_page("https://example.org/", conv_id="c1")
    assert out["ok"] and out["pane_id"] == f"{PRIVATE}::a1"
    assert out["note"] == "The person's saved logins are locked, so this page is private."
    assert seen["rpc"][-1] == ("open_plugin_panel", {"plugin_id": "browser", "panel_id": "browser", "title": "Browser",
                                                     "background": True, "instance": "privateagent"})
    # Only tabs were opened: nothing that could put a Windows Hello prompt up.
    assert {method for method, _ in seen["rpc"]} == {"open_plugin_panel"}
    assert seen["went"] == [(f"{PRIVATE}::a1", "https://example.org/")]


def test_a_locked_page_already_open_goes_straight_to_the_private_window(monkeypatch) -> None:
    seen = _app(monkeypatch, "locked", listed=True)
    pid, why = plugin._browser_tab()
    assert (pid, why) == (f"{PRIVATE}::a1", "")
    assert [params.get("instance") for _, params in seen["rpc"]] == ["privateagent"]


@pytest.mark.parametrize("locked", ["", None])
def test_open_logins_and_older_apps_use_the_agents_window(monkeypatch, locked) -> None:
    seen = _app(monkeypatch, locked)
    out = plugin.open_page("https://example.org/", conv_id="c1")
    assert out["ok"] and out["pane_id"] == f"{MAIN}~agents::a1" and "note" not in out
    assert [params.get("instance") for _, params in seen["rpc"]] == ["agents"]


def test_a_workflow_still_brings_up_the_persons_own_window(monkeypatch) -> None:
    seen = _app(monkeypatch, "locked")
    out = plugin._open_node({"inputs": {"url": "https://example.org/"}})
    assert out["ok"] and out["pane_id"] == f"{MAIN}::a1"
    assert [params.get("instance") for _, params in seen["rpc"]] == [None]


def test_no_private_window_is_said_not_swapped_for_the_locked_one(monkeypatch) -> None:
    _app(monkeypatch, "locked", private_opens=False)
    out = plugin.open_page("https://example.org/", conv_id="c1")
    assert out["ok"] is False and "private Browser window" in out["error"]


def test_page_tools_use_the_private_window_while_locked(monkeypatch) -> None:
    seen = _app(monkeypatch, "locked")
    seen["overlay"].list_panes = lambda: [{"pane_id": f"{MAIN}::a1", "locked": "locked"},
                                          {"pane_id": f"{PRIVATE}::a1", "locked": "", "private": True}]
    seen["overlay"].agent_sites = lambda: ["example.org"]
    seen["overlay"].sensitive_site = lambda u: False
    plugin._UNSAVED.add(f"{PRIVATE}::a1")  # an agent opened it
    assert plugin._agent_page("", "c1") == (f"{PRIVATE}::a1", "")

    seen["overlay"].list_panes = lambda: [{"pane_id": f"{MAIN}::a1", "locked": "locked"}]
    pid, why = plugin._agent_page("", "c1")
    assert pid == "" and "browser_open" in why and "locked" in why


def test_navigate_leaves_the_locked_page_for_the_private_window(monkeypatch) -> None:
    seen = _app(monkeypatch, "gone")
    out = plugin.navigate_page("https://example.org/next")
    assert out["ok"] and out["pane_id"] == f"{PRIVATE}::a1" and out["note"]
    assert seen["went"] == [(f"{PRIVATE}::a1", "https://example.org/next")]
