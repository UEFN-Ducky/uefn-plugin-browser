"""A page tab is off for agents until the person turns it on (the robot in the toolbar), and the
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
from urllib.parse import urlsplit

import pytest
from fake_app import MAIN, ducky

_SPEC = importlib.util.spec_from_file_location(
    "browser_plugin_agents_off", Path(__file__).resolve().parents[1] / "backend" / "__init__.py"
)
plugin = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(plugin)

T1, T2, OTHER = f"{MAIN}::t1", f"{MAIN}::t2", f"{MAIN}~work::t3"


def forget(monkeypatch) -> None:
    """The plugin as it is right after a start: nothing opened, seen or refused yet."""
    for name, empty in (("_SEEN_ON", set()), ("_UNSAVED", set()), ("_CHAT_TABS", {}), ("_REFUSED_TABS", set()), ("_TAB_LOCKS", {})):
        monkeypatch.setattr(plugin, name, empty)


def browser(monkeypatch, on: str = "") -> types.SimpleNamespace:
    """A Browser with two windows and three tabs of the person's, every site allowed, and agents
    let into *on*. `done`: what was done to a page; `prefs`: the plugin's settings."""
    forget(monkeypatch)
    done: list[tuple] = []
    prefs: dict = {"homepage": "https://home.example", "agentsOn": on}
    panes = [{"pane_id": p, "url": f"https://site.example/{p[-2:]}", "title": p[-2:], "agents": True} for p in (T1, T2, OTHER)]

    def pick(pid="", allow_fallback=True):
        ids = [p["pane_id"] for p in panes]
        inside = [i for i in ids if pid and (i == pid or i.startswith(pid + "::"))]
        return inside[0] if inside else overlay.shown if not pid or allow_fallback else ""

    def tab_command(window, action, **data):
        done.append((action, window))
        if action == "new":
            panes.append({"pane_id": f"{window}::{data['tab']}", "url": data["url"], "title": "", "agents": True})
        return {"ok": True}

    def panel_rpc(method, params, timeout):
        if method == "browser_sites":
            overlay.asked_app.append((params["action"], params["host"], params["conv_id"]))
            return overlay.app_says
        window = MAIN + ("~" + params["instance"] if "instance" in params else "")
        if not any(p["pane_id"].startswith(window + "::") for p in panes):
            panes.append({"pane_id": f"{window}::h1", "url": "https://home.example", "title": "Home", "agents": True})
        return {"tab": window}

    def save(plugin_id, new):
        prefs.clear()
        prefs.update(new)
        return {"ok": True}

    overlay = types.SimpleNamespace(
        done=done, prefs=prefs, panes=panes, shown=T1, pushed=[], asked_app=[], app_says={"ok": True, "pending": False},
        list_panes=lambda: panes,
        pick_pane_id=pick,
        get_state=lambda pid: next((p for p in panes if p["pane_id"] == pid), {}),
        cdp_info=lambda: {},
        normalize_url=lambda u: u,
        is_app_ui_url=lambda u: False,
        site_of=lambda u: urlsplit(u).hostname or "",
        navigate=lambda pid, url: done.append(("navigate", pid)) or {"ok": True},
        command=lambda pid, command: done.append((command, pid)) or {"ok": True},
        evaluate=lambda pid, js, timeout_s=0: done.append(("evaluate", pid)) or {"ok": True, "value": {}},
        devtools=lambda pid, method, params, timeout_s=0: done.append((method, pid)) or {"ok": True},
        site_security_info=lambda pid: done.append(("security", pid)) or {"ok": True},
        push_tab_command=tab_command,
        saved_logins=lambda: {"ok": True, "accounts": [{"id": "a1", "site": "x.com", "user": "pond"}]},
        sign_in=lambda pid, login: done.append(("sign_in", pid)) or {"ok": True},
    )
    api = types.ModuleType("backend.plugin_api")
    api.browser_overlay = overlay
    api.prefs_plugin_get = lambda plugin_id: dict(prefs)
    api.prefs_plugin_set = save
    api.push_ui_event = overlay.pushed.append
    api.cache_get = lambda plugin_id, key: {}
    api.owned_ports = lambda conv_id: {5173}
    api.panel_rpc = panel_rpc
    monkeypatch.setitem(sys.modules, "backend", types.ModuleType("backend"))
    monkeypatch.setitem(sys.modules, "backend.plugin_api", api)
    monkeypatch.setattr(plugin.time, "sleep", lambda s: None)
    return overlay


# Every tool that reads, looks at, uses, moves or closes a tab.
TOOLS = [
    ("navigate", {"url": "https://x.com"}), ("command", {"command": "back"}), ("site_security", {}), ("switch_tab", {}),
    ("close_tab", {}), ("capture_page", {}), ("read_page", {}), ("look_page", {}), ("click_page", {"ref": "e1"}),
    ("type_page", {"ref": "e1", "text": "hi"}), ("press_page", {"key": "Enter"}), ("attach_page", {"path": "a.png"}),
    ("hover_page", {"ref": "e1"}), ("drag_page", {"ref": "e1", "to": "e2"}), ("wait_page", {"text": "hi"}),
    ("batch_page", {"steps": [{"press": "Tab"}]}), ("sign_in", {"login": "a1"}),
]


@pytest.mark.parametrize(("tool", "params"), TOOLS, ids=[name for name, _ in TOOLS])
def test_a_tab_is_off_for_every_tool(monkeypatch, tool: str, params: dict) -> None:
    overlay = browser(monkeypatch)
    out = plugin._PANE_WORK[tool](**params, pane_id=T1, conv_id="c")
    assert out["ok"] is False and out["need_tab"] == T1 and out["error"].startswith("This tab is off for agents.")
    assert overlay.done == []


@pytest.mark.parametrize("tool", ["command", "site_security", "look_page"])
def test_the_tab_on_screen_is_off_too(monkeypatch, tool: str) -> None:
    overlay = browser(monkeypatch)
    params = {"command": "back"} if tool == "command" else {}
    assert plugin._PANE_WORK[tool](**params, conv_id="c")["need_tab"] == T1
    assert overlay.done == []


def test_a_tab_that_is_off_shows_nothing_of_itself(monkeypatch) -> None:
    browser(monkeypatch, on=T2)
    listed = plugin.tabs_info()
    assert listed["tabs"] == [
        {"pane_id": T1, "agents": "off"},
        {"pane_id": T2, "url": "https://site.example/t2", "title": "t2", "active": False},
        {"pane_id": OTHER, "agents": "off"},
    ]
    assert listed["windows"] == [{"window": MAIN, "tabs": [T1, T2]}, {"window": f"{MAIN}~work", "tabs": [OTHER]}]
    assert plugin.status_info()["panes"][0] == {"pane_id": T1, "agents": "off"}


def test_turning_a_tab_on_opens_that_tab_only(monkeypatch) -> None:
    overlay = browser(monkeypatch, on=T2)
    overlay.prefs["agentsOff"] = MAIN  # the setting from before counts no more
    assert plugin._agent_page(T2, "c") == (T2, "")
    for off in (T1, OTHER):
        with pytest.raises(plugin._NeedTab):
            plugin._agent_page(off, "c")


def test_a_setting_that_cannot_be_read_keeps_agents_out(monkeypatch) -> None:
    overlay = browser(monkeypatch, on=T1)

    def broken(plugin_id):
        raise OSError("locked")

    sys.modules["backend.plugin_api"].prefs_plugin_get = broken
    pid, why = plugin._agent_page(T1, "c")
    assert pid == "" and "can't be read" in why
    assert plugin.run_command("back", T1)["ok"] is False and overlay.done == []
    assert [t["agents"] for t in plugin.tabs_info()["tabs"]] == ["off"] * 3


def test_a_tab_the_person_turned_off_again_is_not_asked_for(monkeypatch) -> None:
    overlay = browser(monkeypatch, on=T1)
    assert plugin._agent_page(T1, "c") == (T1, "")
    overlay.prefs["agentsOn"] = ""
    pid, why = plugin._agent_page(T1, "c")
    assert pid == "" and "turned agents off for this tab" in why


def test_an_account_page_is_refused_without_a_question_or_its_name(monkeypatch) -> None:
    overlay = browser(monkeypatch)
    overlay.panes[0].update(url="https://bank.example/", agents=False, person_only=True, limited=True)
    out = plugin._PANE_WORK["look_page"](pane_id=T1, conv_id="c")
    assert "need_tab" not in out and "only the person uses it" in out["error"] and "bank" not in str(out)
    # On for agents changes nothing about it.
    overlay.prefs["agentsOn"] = T1
    assert "only the person uses it" in plugin._agent_page(T1, "c")[1]


def test_a_local_page_is_asked_for_only_when_this_chat_serves_it(monkeypatch) -> None:
    overlay = browser(monkeypatch)
    overlay.panes[0]["url"] = "http://localhost:9999/secret"
    out = plugin._PANE_WORK["look_page"](pane_id=T1, conv_id="c")
    assert "need_tab" not in out and "9999" not in str(out)
    overlay.panes[0]["url"] = "http://localhost:5173/"
    assert plugin._PANE_WORK["look_page"](pane_id=T1, conv_id="c")["need_tab"] == T1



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


# ── The robot in the toolbar ──

GREEN = "!document.getElementById('agents').classList.contains('off') && !!document.querySelector('.ptab.is-active.agents-on')"
GREY = "document.getElementById('agents').classList.contains('off') && !document.querySelector('.ptab.is-active.agents-on')"


def _on(app) -> set[str]:
    value = json.loads(app.disk.rows["me"]["prefs"]).get("agentsOn", "")
    return set(filter(None, value.split(",")))


def _pane(app) -> str:
    return f"{MAIN}::{app.calls('browser.open')[0]['tab']}"


def test_a_tab_starts_grey_and_a_press_lets_agents_in() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab, pane = app.tab(), _pane(app)
        tab.wait_for_function(GREY)
        assert tab.get_attribute("#agents", "title") == "Agents can't see this tab. Press to let them in."
        tab.click("#agents")
        app.wait_saved(lambda: _on(app) == {pane})
        tab.wait_for_function(GREEN)
        assert tab.get_attribute("#agents", "title") == "Agents can use this tab. Press to keep them out."

        # Still on tomorrow: the page tab comes back under the id it was saved for.
        app.wait_saved(lambda: any(t["id"] == pane.split("::")[1] for w in app.saved("windows").get("windows", {}).values()
                                   for t in w["tabs"]), "the page tab")
        app.restart()
        app.wait_strip(["*UEFNDUCKY"])
        assert _pane(app) == pane
        app.tab().wait_for_function(GREEN)
        app.tab().click("#agents")
        app.wait_saved(lambda: _on(app) == set())
        app.tab().wait_for_function(GREY)


def test_a_press_counts_for_that_tab_only_and_another_windows_stays() -> None:
    other = MAIN + "~work"
    with ducky(tabs=(MAIN, other)) as app:
        app.wait_strip(["*UEFNDUCKY"])
        app.wait_strip(["*UEFNDUCKY"], other)
        tab = app.tab()
        tab.click("#agents")
        app.wait_saved(lambda: len(_on(app)) == 1)
        tab.click("#newtab")
        tab.wait_for_function(GREY)
        assert tab.evaluate("document.querySelectorAll('.ptab.agents-on').length") == 1
        app.tab(other).click("#agents")
        app.wait_saved(lambda: {p.split("::")[0] for p in _on(app)} == {MAIN, other})


def test_a_change_lost_to_another_windows_save_is_made_again() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        pane = _pane(app)
        app.tab().click("#agents")
        app.wait_saved(lambda: _on(app) == {pane})
        app.page.evaluate("() => { bag.agentsOn = 'elsewhere::t1'; savePrefs(); }")
        app.wait_saved(lambda: _on(app) == {pane, "elsewhere::t1"})


def test_an_agents_yes_in_the_chat_turns_the_robot_green() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        app.wait_scripts()
        app.page.evaluate("pane => { bag.agentsOn = pane; savePrefs(); }", _pane(app))
        app.tab().wait_for_function(GREEN)


def test_a_page_opened_from_an_agents_tab_is_on_too_until_it_closes() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab, pane = app.tab(), _pane(app)
        tab.click("#agents")
        app.wait_saved(lambda: _on(app) == {pane})
        app.push({"type": "browser_pane_new_window", "pane_id": pane, "url": "https://mail.example/"})
        app.wait_saved(lambda: len(_on(app)) == 2)
        tab.wait_for_function(GREEN)
        tab.click(".ptab.is-active .ptab-close")
        app.wait_saved(lambda: _on(app) == {pane})


def test_a_page_opened_from_a_tab_that_is_off_stays_off() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        app.push({"type": "browser_pane_new_window", "pane_id": _pane(app), "url": "https://mail.example/"})
        app.wait_strip(["UEFNDUCKY", "*MAIL"])
        app.tab().wait_for_function(GREY)
        assert _on(app) == set()


def test_an_account_page_can_not_be_given_to_agents() -> None:
    with ducky() as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab, pane = app.tab(), _pane(app)
        tab.click("#agents")
        app.wait_saved(lambda: _on(app) == {pane})
        app.page.wait_for_timeout(100)  # the first page's own events are through
        app.push({"type": "browser_pane_state", "pane_id": pane, "url": "https://accounts.google.com/", "title": "Sign in",
                  "agents": False, "person_only": True})
        tab.wait_for_function("document.getElementById('agents').disabled && document.getElementById('agents').classList.contains('off')")
        assert tab.get_attribute("#agents", "title") == "Agents never use account and payment pages."


def test_a_choice_that_was_not_saved_is_not_shown_as_made() -> None:
    with ducky(refusals=True) as app:
        app.wait_strip(["*UEFNDUCKY"])
        tab = app.tab()
        tab.evaluate("() => { note = (text) => { window.noted = text; }; }")
        app.page.evaluate("() => { window.__answers['prefs.get'] = Promise.reject(new Error('locked')); }")
        tab.click("#agents")
        tab.wait_for_function("(window.noted || '').startsWith(\"The agent switch couldn't be saved\")")
        assert tab.evaluate(GREY)
