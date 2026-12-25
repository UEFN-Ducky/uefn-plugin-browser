"""Agents use a signed-in site in the Browser tab only after the person allows it in the chat."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "browser_plugin_sites", Path(__file__).resolve().parents[1] / "backend" / "__init__.py"
)
plugin = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(plugin)


APP = "plugin:browser:browser"


def _overlay(monkeypatch, url: str, sites: list[str]) -> types.SimpleNamespace:
    """A page in a tab the person let agents into: only the site is still a question."""
    for name, empty in (("_SEEN_ON", set()), ("_UNSAVED", set()), ("_CHAT_TABS", {}), ("_REFUSED_TABS", set())):
        monkeypatch.setattr(plugin, name, empty)
    prefs = {"agentsOn": f"pane1,{APP}::t1,{APP}::t2"}
    host = types.ModuleType("frontend.ui_web.plugin_host_api")
    host.prefs_plugin_get = lambda plugin_id: dict(prefs)
    host.prefs_plugin_set = lambda plugin_id, new: prefs.update(new) or {"ok": True}
    host.cache_get = lambda plugin_id, key: {"windows": {f"{APP}~agents": {"tabs": [{"id": "t9"}]}}}
    push = types.ModuleType("frontend.ui_web.agent_turns.push")
    push.push_ui_event = lambda event: None
    monkeypatch.setitem(sys.modules, "frontend.ui_web.plugin_host_api", host)
    monkeypatch.setitem(sys.modules, "frontend.ui_web.agent_turns", types.ModuleType("frontend.ui_web.agent_turns"))
    monkeypatch.setitem(sys.modules, "frontend.ui_web.agent_turns.push", push)
    overlay = types.SimpleNamespace(
        pick_pane_id=lambda pane_id="": "pane1",
        get_state=lambda pid: {"url": url},
        agent_sites=lambda: list(sites),
        site_of=lambda u: "x.com",
        sensitive_site=lambda u: "accounts.google.com" in u,
    )
    ui_web = types.ModuleType("frontend.ui_web")
    ui_web.browser_overlay = overlay
    monkeypatch.setitem(sys.modules, "frontend", types.ModuleType("frontend"))
    monkeypatch.setitem(sys.modules, "frontend.ui_web", ui_web)
    monkeypatch.setitem(sys.modules, "frontend.ui_web.browser_overlay", overlay)
    return overlay


def test_a_site_needs_the_persons_ok(monkeypatch) -> None:
    _overlay(monkeypatch, "https://x.com/home", [])
    with pytest.raises(plugin._NeedSite) as need:
        plugin._agent_page("", "c")
    assert need.value.host == "x.com"
    assert plugin._site_checked(plugin.look_page)(conv_id="c")["need_site"] == "x.com"

    _overlay(monkeypatch, "https://mobile.x.com/home", ["x.com"])
    assert plugin._agent_page("", "c") == ("pane1", "")
    _overlay(monkeypatch, "https://evilx.com/", ["x.com"])
    with pytest.raises(plugin._NeedSite):
        plugin._agent_page("", "c")
    _overlay(monkeypatch, "https://www.linkedin.com/feed/", ["*"])
    assert plugin._agent_page("", "c") == ("pane1", "")
    _overlay(monkeypatch, "https://accounts.google.com/signin", ["*"])
    pid, why = plugin._agent_page("", "c")
    assert pid == "" and "only the person" in why


def test_localhost_only_for_this_chats_sandbox(monkeypatch) -> None:
    _overlay(monkeypatch, "http://127.0.0.1:9999/", ["127.0.0.1"])
    service = types.ModuleType("backend.sandbox.service")
    service.owned_ports = lambda conv_id: {5199}
    monkeypatch.setitem(sys.modules, "backend", types.ModuleType("backend"))
    monkeypatch.setitem(sys.modules, "backend.sandbox", types.ModuleType("backend.sandbox"))
    monkeypatch.setitem(sys.modules, "backend.sandbox.service", service)
    pid, why = plugin._agent_page("", "c")
    assert pid == "" and "sandbox" in why


@pytest.mark.parametrize("answer", ["x.com", "*", ""])
def test_site_work_asks_once_then_runs_again(monkeypatch, answer: str) -> None:
    _overlay(monkeypatch, "https://x.com/home", [])
    runs: list[dict] = []
    saved: list[list[str]] = []

    def pane_work(name, **params):
        runs.append(params)
        return {"ok": False, "need_site": "x.com"} if len(runs) == 1 else {"ok": True, "text": "home"}

    monkeypatch.setattr(plugin, "_pane_work", pane_work)
    monkeypatch.setattr(plugin, "_calling_chat", lambda: "c")
    monkeypatch.setattr(plugin, "_ask_site", lambda host: answer)
    monkeypatch.setattr(plugin, "_set_sites", lambda sites: saved.append(sites) or "")
    out = plugin._site_work("look_page", pane_id="")
    if answer:
        assert out == {"ok": True, "text": "home"} and saved == [[answer]] and len(runs) == 2
    else:
        assert out["ok"] is False and saved == [] and len(runs) == 1


@pytest.mark.parametrize("why", ["", "The person didn't let agents use x.com.", "Sign in to Ducky to let agents use sites."])
def test_a_new_app_asks_and_keeps_the_answer_itself(monkeypatch, why: str) -> None:
    overlay = _overlay(monkeypatch, "https://x.com/home", [])
    asked: list[tuple] = []
    overlay.ask_site = lambda host, conv_id: asked.append((host, conv_id)) or why
    runs: list[dict] = []

    def pane_work(name, **params):
        runs.append(params)
        return {"ok": False, "need_site": "x.com"} if len(runs) == 1 else {"ok": True, "text": "home"}

    def never(*_a, **_k):
        raise AssertionError("the plugin must not ask or save the answer on an app that does")

    monkeypatch.setattr(plugin, "_pane_work", pane_work)
    monkeypatch.setattr(plugin, "_calling_chat", lambda: "c")
    monkeypatch.setattr(plugin, "_ask_site", never)
    monkeypatch.setattr(plugin, "_set_sites", never)
    out = plugin._site_work("look_page", pane_id="")
    assert asked == [("x.com", "c")]
    if why:
        assert out == {"ok": False, "error": why} and len(runs) == 1
    else:
        assert out == {"ok": True, "text": "home"} and len(runs) == 2


def _sites_tool(monkeypatch):
    tools: dict = {}
    api = types.SimpleNamespace(
        log=lambda *a: None, register_pipeline_node=lambda *a: None, register_panel_rpc=lambda *a: None,
        tool=lambda name, intent="", **_k: (lambda fn: tools.setdefault(name, fn)),
    )
    monkeypatch.setattr(plugin, "_register_chrome", lambda api: None)
    plugin.register(api)
    return tools["browser_agent_sites"]


@pytest.mark.parametrize(("remove", "sent"), [("x.com", "x.com"), ("all", "*"), ("*", "*")])
def test_taking_a_site_back_goes_through_ducky(monkeypatch, remove: str, sent: str) -> None:
    import json

    sites = ["x.com", "y.com"]
    overlay = _overlay(monkeypatch, "https://x.com/", [])
    overlay.agent_sites = lambda: list(sites)
    removed: list[str] = []

    def remove_site(host):
        removed.append(host)
        sites[:] = [] if host == "*" else [s for s in sites if s != host]
        return ""

    overlay.remove_site = remove_site
    monkeypatch.setattr(plugin, "_set_sites", lambda s: pytest.fail("the plugin wrote the list itself"))
    out = json.loads(_sites_tool(monkeypatch)(remove=remove))
    assert removed == [sent] and out == {"ok": True, "sites": sites}

    overlay.remove_site = lambda host: "Ducky's window isn't open."
    assert json.loads(_sites_tool(monkeypatch)(remove="y.com"))["ok"] is False


def test_an_older_app_takes_a_site_back_from_the_prefs(monkeypatch) -> None:
    import json

    _overlay(monkeypatch, "https://x.com/", ["x.com", "y.com"])
    saved: list[list[str]] = []
    monkeypatch.setattr(plugin, "_set_sites", lambda s: saved.append(s) or "")
    assert json.loads(_sites_tool(monkeypatch)(remove="x.com")) == {"ok": True, "sites": ["y.com"]}
    assert saved == [["y.com"]]


def test_the_app_says_when_agents_may_use_a_page(monkeypatch) -> None:
    overlay = _overlay(monkeypatch, "https://x.com/home", [])
    overlay.get_state = lambda pid: {"url": "https://x.com/home", "agents": True}
    assert plugin._agent_page("", "c") == ("pane1", "")

    overlay.get_state = lambda pid: {"url": "https://x.com/home", "agents": False}
    overlay.agent_sites = lambda: ["*"]  # the app's word counts, not an old list
    with pytest.raises(plugin._NeedSite):
        plugin._agent_page("", "c")

    # The app gives the site alone, so only it can tell github.com/settings from github.com.
    overlay.get_state = lambda pid: {"url": "https://github.com/", "agents": False, "limited": True, "person_only": True}
    pid, why = plugin._agent_page("", "c")
    assert pid == "" and "only the person" in why


def test_a_page_on_this_pc_keeps_its_sandbox_check(monkeypatch) -> None:
    overlay = _overlay(monkeypatch, "http://127.0.0.1:9999/", [])
    overlay.get_state = lambda pid: {"url": "http://127.0.0.1:9999/", "agents": True}
    service = types.ModuleType("backend.sandbox.service")
    service.owned_ports = lambda conv_id: {5199}
    monkeypatch.setitem(sys.modules, "backend", types.ModuleType("backend"))
    monkeypatch.setitem(sys.modules, "backend.sandbox", types.ModuleType("backend.sandbox"))
    monkeypatch.setitem(sys.modules, "backend.sandbox.service", service)
    pid, why = plugin._agent_page("", "c")
    assert pid == "" and "sandbox" in why


def test_a_limited_tab_shows_only_its_site(monkeypatch) -> None:
    app = "plugin:browser:browser"
    overlay = _overlay(monkeypatch, "", [])
    overlay.list_panes = lambda: [
        {"pane_id": f"{app}::t1", "url": "https://x.com/", "title": "X"},
        {"pane_id": f"{app}::t2", "limited": True, "url": "https://bank.example/", "title": "", "agents": False},
    ]
    overlay.pick_pane_id = lambda pid="", allow_fallback=True: f"{app}::t2"
    overlay.cdp_info = lambda: {}
    assert plugin.tabs_info()["tabs"] == [
        {"pane_id": f"{app}::t1", "url": "https://x.com/", "title": "X", "active": False},
        {"pane_id": f"{app}::t2", "site": "bank.example", "limited": True, "active": True},
    ]
    assert plugin.status_info()["panes"][1] == {"pane_id": f"{app}::t2", "site": "bank.example", "limited": True}
    overlay.get_state = lambda pid: {"limited": True, "url": "https://bank.example/", "title": ""}
    assert plugin._card(f"{app}::t2")["title"] == "bank.example"
    # Older apps send no limited rows: tabs look as they always did.
    overlay.get_state = lambda pid: {"url": "https://x.com/", "title": "X"}
    assert plugin._card(f"{app}::t1")["title"] == "X · x.com"


@pytest.mark.parametrize(("answer", "said"), [
    ({"ok": False, "error": "cancelled"}, {"ok": False, "error": "The person kept their logins."}),
    ({"ok": True, "cleared": ["cookies"]}, {"ok": True, "cleared": ["cookies"]}),
    ({"ok": False, "error": "busy"}, {"ok": False, "error": "busy"}),
])
def test_clear_data_says_when_the_person_kept_their_logins(monkeypatch, answer, said) -> None:
    overlay = _overlay(monkeypatch, "", [])
    overlay.clear_browsing_data = lambda kinds: dict(answer)
    assert plugin.clear_data("cookies") == said


def test_a_page_of_the_same_site_counts_as_loaded_once_it_was_seen_loading(monkeypatch) -> None:
    # Of a site agents may not use only the name is known: the address never changes.
    overlay = _overlay(monkeypatch, "", [])
    states = iter([{"loading": False}, {"loading": True}, {"loading": False}])
    overlay.get_state = lambda pid: {"url": "https://x.com/", **next(states)}
    monkeypatch.setattr(plugin.time, "sleep", lambda s: None)
    plugin._wait_loaded("pane1", "https://x.com/")
    assert next(states, None) is None


def test_agents_open_switch_and_close_page_tabs(monkeypatch) -> None:
    app = "plugin:browser:browser"
    overlay = _overlay(monkeypatch, "https://x.com/", [])
    panes = [{"pane_id": f"{app}::t1", "url": "https://x.com/", "title": "X"}]
    sent: list[tuple] = []

    def push(app_tab, action, **data):
        sent.append((app_tab, action, data))
        if action == "new":
            panes.append({"pane_id": f"{app_tab}::{data['tab']}", "url": data["url"], "title": ""})
        return {"ok": True}

    overlay.list_panes = lambda: panes
    overlay.push_tab_command = push
    overlay.pick_pane_id = lambda pid="", allow_fallback=True: (
        pid if any(p["pane_id"] == pid for p in panes) else ("" if pid else panes[0]["pane_id"]))
    overlay.normalize_url = lambda u: u
    overlay.is_app_ui_url = lambda u: False
    # The agents' window came back with a page of before: the new tab is one of its own beside it.
    monkeypatch.setattr(plugin, "_open_tab", lambda front, instance="": (f"{app}~{instance}::t9", ""))

    out = plugin.new_tab("https://linkedin.com/feed")
    assert out["ok"] and out["pane_id"].startswith(f"{app}~agents::a") and sent[-1][1] == "new"
    listed = plugin.tabs_info()["tabs"]
    assert [t["active"] for t in listed] == [True, False]
    assert plugin.switch_tab(out["pane_id"]) == {"ok": True} and sent[-1][1] == "switch"
    assert plugin.close_tab(out["pane_id"]) == {"ok": True} and sent[-1][:2] == (f"{app}~agents", "close")
    assert plugin.close_tab(f"{app}::nope")["ok"] is False


def test_bad_refs_and_keys_are_refused_before_the_page() -> None:
    assert "isn't a ref" in plugin._click_ref("pane1", "e1'); alert(1); ('")
    assert "isn't a key" in plugin._press("pane1", "F13")


def test_look_marks_what_can_be_clicked_and_point_finds_it() -> None:
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="msedge")
        except Exception as exc:  # no Edge / browser on this machine
            pytest.skip(f"no browser: {exc}")
        page = browser.new_page()
        page.set_content('<p>Hello</p><button aria-label="Post">x</button><div contenteditable="true" style="height:20px">'
                         '</div><button style="display:none">hidden</button><a href="/n">Next</a>')
        out = page.evaluate(plugin._LOOK_JS % 1000)
        names = [(e["ref"], e["name"]) for e in out["elements"]]
        assert names == [("e1", "Post"), ("e2", ""), ("e3", "Next")]
        assert "Hello" in out["text"]
        point = page.evaluate(plugin._POINT_JS % "e1")
        assert point["ok"] and point["x"] > 0 and point["y"] > 0
        assert page.evaluate(plugin._POINT_JS % "e9") == {"ok": False}

        page.set_content('<input type="password" value="hunter2"><input autocomplete="one-time-code" value="123456">'
                         '<input value="draft">')
        out = page.evaluate(plugin._LOOK_JS % 1000)
        assert "hunter2" not in str(out) and "123456" not in str(out) and "draft" in str(out)
        assert [e.get("secret", False) for e in out["elements"]] == [True, True, False]
        assert page.evaluate(plugin._POINT_JS % "e1")["secret"] is True
        browser.close()


def test_type_refuses_a_password_box(monkeypatch) -> None:
    overlay = _overlay(monkeypatch, "https://x.com/login", ["x.com"])
    sent: list[str] = []
    overlay.evaluate = lambda pid, js, timeout_s: {"ok": True, "value": {"ok": True, "x": 1, "y": 1, "secret": True}}
    overlay.devtools = lambda pid, method, params, timeout_s: sent.append(method) or {"ok": True}
    out = plugin.type_page("e1", "hunter2", conv_id="c")
    assert out["ok"] is False and "types that themselves" in out["error"] and sent == []
