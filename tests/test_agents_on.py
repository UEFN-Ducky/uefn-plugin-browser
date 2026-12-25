"""An agent that needs a tab of the person's asks for it in the chat, once. A chat the person set to
"Allow everything" isn't asked."""

from __future__ import annotations

import json
import sys
import threading

import pytest
from test_agents_off import T1, T2, browser, plugin


@pytest.fixture
def app(monkeypatch):
    """The Browser of `browser`, with a person who answers `app.answer` in the chat `app.chat`."""
    overlay = browser(monkeypatch)
    overlay.chat, overlay.questions, overlay.asked_site = "c", [], []
    overlay.answer = {"selected": ["allow"]}

    def ask_user(questions):
        overlay.questions.extend(questions)
        return json.dumps({"ok": True, "answers": {q["id"]: overlay.answer for q in questions}})

    sys.modules["backend.plugin_api"].ducky_ask_user = ask_user
    monkeypatch.setattr(plugin, "_calling_chat", lambda: overlay.chat)
    monkeypatch.setattr(plugin, "_pane_work", lambda name, **params: plugin._PANE_WORK[name](**params))
    return overlay


def _site_not_allowed(app, said: str = "") -> None:
    """The site isn't allowed yet; Ducky asks for it itself and the person's answer gives *said*."""
    app.panes[0]["agents"] = False

    def ask_site(host, conv_id):
        app.asked_site.append((host, conv_id))
        if not said:
            app.panes[0]["agents"] = True
        return said

    app.ask_site = ask_site


def test_a_yes_turns_the_tab_on_and_the_tool_runs(app) -> None:
    app.panes[0]["title"] = "Private letter"
    assert plugin._site_work("command", command="back") == {"ok": True}
    [question] = app.questions
    assert question["prompt"] == "Let agents use the tab site.example?" and question["person_only"] is True
    assert [o["label"] for o in question["options"]] == ["Allow this tab", "Not now"]
    assert "letter" not in str(question) and "/t1" not in str(question)
    assert app.done == [("back", T1)]
    assert app.prefs == {"homepage": "https://home.example", "agentsOn": T1}
    # The Browser's pages follow this event to the new setting.
    assert app.pushed == [{"type": "plugin_prefs_changed", "plugin_id": "browser", "prefs": {"agentsOn": T1}}]
    assert plugin._site_work("command", command="reload") == {"ok": True} and len(app.questions) == 1


def test_the_yes_is_for_the_tab_that_was_asked_about(app) -> None:
    ask = sys.modules["backend.plugin_api"].ducky_ask_user

    def goes_on_reading(questions):
        app.shown = T2
        return ask(questions)

    sys.modules["backend.plugin_api"].ducky_ask_user = goes_on_reading
    assert plugin._site_work("command", command="back") == {"ok": True}
    assert app.done == [("back", T1)] and app.prefs["agentsOn"] == T1


def test_a_no_counts_for_the_chat(app) -> None:
    app.answer = {"selected": ["deny"]}
    for _ in range(2):
        out = plugin._site_work("look_page", pane_id=T1)
        assert out["ok"] is False and "Don't ask again" in out["error"] and set(out) == {"ok", "error"}
    assert len(app.questions) == 1 and app.done == [] and app.prefs["agentsOn"] == ""
    app.chat = "another"
    plugin._site_work("look_page", pane_id=T1)
    assert len(app.questions) == 2


@pytest.mark.parametrize("raw", [
    {"ok": True, "answers": {"browser_tab": {"selected": ["allow"]}}, "answered_by": {"name": "Lead"}},
    {"ok": True, "answers": {"browser_tab": {"selected": [], "text": "allow"}}},
    {"ok": True, "answers": {"browser_site": {"selected": ["allow"]}}},
    {"ok": False, "cancelled": True},
    "not json",
])
def test_only_the_persons_own_pick_is_a_yes(app, raw) -> None:
    sys.modules["backend.plugin_api"].ducky_ask_user = lambda questions: raw if isinstance(raw, str) else json.dumps(raw)
    assert plugin._site_work("command", command="back", pane_id=T1)["ok"] is False
    assert app.done == [] and app.prefs["agentsOn"] == ""


def test_tab_and_site_missing_is_one_question(app) -> None:
    _site_not_allowed(app)
    assert plugin._site_work("command", command="back") == {"ok": True}
    assert app.asked_site == [("site.example", "c")] and app.questions == []
    assert app.prefs["agentsOn"] == T1


def test_a_no_to_the_site_keeps_the_tab_off(app) -> None:
    _site_not_allowed(app, "The person didn't let agents use site.example.")
    for _ in range(2):
        assert plugin._site_work("look_page", pane_id=T1)["ok"] is False
    assert len(app.asked_site) == 1 and app.questions == [] and app.prefs["agentsOn"] == ""


def test_two_tools_at_once_ask_one_question(app) -> None:
    ask = sys.modules["backend.plugin_api"].ducky_ask_user

    def slowly(questions):
        threading.Event().wait(0.2)
        return ask(questions)

    sys.modules["backend.plugin_api"].ducky_ask_user = slowly
    outs: list[dict] = []
    tools = [threading.Thread(target=lambda: outs.append(plugin._site_work("command", command="back", pane_id=T1))) for _ in range(2)]
    for tool in tools:
        tool.start()
    for tool in tools:
        tool.join(10)
    assert outs == [{"ok": True}] * 2 and len(app.questions) == 1


def test_a_chat_that_may_do_everything_is_not_asked(app) -> None:
    app.app_says = {"ok": True, "pending": False, "everything": True}
    assert plugin._site_work("command", command="back") == {"ok": True}
    assert app.questions == [] and app.asked_app == [("ask", "site.example", "c")] and app.prefs["agentsOn"] == T1


@pytest.mark.parametrize("says", [{"ok": True, "pending": False}, {"ok": True, "everything": "yes"},
                                  {"ok": False, "everything": True}, {"error": "panel not open"}])
def test_an_app_that_does_not_say_it_leaves_the_question(app, says) -> None:
    app.app_says = says
    assert plugin._site_work("command", command="back") == {"ok": True}
    assert len(app.questions) == 1


def test_everything_gives_no_account_page_and_no_tab_that_was_turned_off(app) -> None:
    app.app_says = {"ok": True, "pending": False, "everything": True}
    app.panes[0].update(url="https://paypal.example/", agents=False, person_only=True)
    out = plugin._site_work("look_page", pane_id=T1)
    assert out["ok"] is False and "only the person uses it" in out["error"]
    app.prefs["agentsOn"] = T2
    assert plugin._site_work("command", command="back", pane_id=T2) == {"ok": True}
    app.prefs["agentsOn"] = ""
    assert "turned agents off" in plugin._site_work("command", command="back", pane_id=T2)["error"]
    assert app.questions == [] and app.asked_app == [] and app.prefs["agentsOn"] == ""
