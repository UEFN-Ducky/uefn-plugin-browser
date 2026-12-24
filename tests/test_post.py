"""Writing a post for the person: paragraphs in a rich text box, and a picture from the chat, in a
real browser over the same DevTools calls the app allows."""

from __future__ import annotations

import contextlib
import importlib.util
import sys
import types
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("browser_plugin_post", Path(__file__).resolve().parents[1] / "backend" / "__init__.py")
plugin = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(plugin)

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 1500  # more than one part
POST = "Big news #ducks\n\nWe shipped it.\nThanks @duck"

# A post box that sends on Enter, as message boxes do, and three ways sites take a photo.
PAGE = """<body><div id="box" contenteditable="true" aria-label="Post text" style="min-height:80px;white-space:pre-wrap"></div>
<button id="made">Made on the fly</button><label>Label<input id="labelled" type="file" accept="image/*" style="display:none"></label>
<button id="nothing">Nothing</button><script>
window.sent = 0; window.got = [];
box.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sent++; } });
const take = async (e) => { const f = e.target.files[0]; got.push([f.name, f.type, f.size, new Uint8Array(await f.arrayBuffer())[300]]); };
labelled.addEventListener('change', take);
made.onclick = () => setTimeout(() => { const i = document.createElement('input'); i.type = 'file'; i.onchange = take; i.click(); }, 300);
</script></body>"""


@contextlib.contextmanager
def _site(monkeypatch, folder: Path, html: str = PAGE):
    """A page of an allowed site in a real browser; `page.choosers` counts the PC's file windows."""
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="msedge")
        except Exception as exc:  # no Edge / browser on this machine
            pytest.skip(f"no browser: {exc}")
        page = browser.new_page()
        page.set_content(html)
        choosers: list = []
        page.on("filechooser", lambda chooser: choosers.append(chooser))
        cdp = page.context.new_cdp_session(page)

        def devtools(pid, method, params=None, timeout_s=0):
            return {"ok": True, "reply": cdp.send(method, params or {})}

        def evaluate(pid, js, timeout_s=0):
            out = cdp.send("Runtime.evaluate", {"expression": js, "awaitPromise": True, "returnByValue": True})
            return {"ok": "exceptionDetails" not in out, "value": out["result"].get("value")}

        api = types.ModuleType("backend.plugin_api")
        api.browser_overlay = types.SimpleNamespace(devtools=devtools, evaluate=evaluate)
        api.chat_attachments_dir = lambda conv_id: folder
        monkeypatch.setitem(sys.modules, "backend", types.ModuleType("backend"))
        monkeypatch.setitem(sys.modules, "backend.plugin_api", api)
        monkeypatch.setattr(plugin, "_agent_page", lambda pane_id, conv_id: ("p", ""))
        monkeypatch.setattr(plugin, "_card", lambda pid, *a: {})
        yield page, choosers
        browser.close()


def _ref(name: str) -> str:
    return next(e["ref"] for e in plugin.look_page(conv_id="c")["elements"] if e["name"] == name)


def test_a_post_keeps_its_paragraphs_and_is_not_sent(monkeypatch, tmp_path) -> None:
    with _site(monkeypatch, tmp_path) as (page, _):
        out = plugin.type_page(_ref("Post text"), POST, conv_id="c")
        assert out["ok"], out
        assert [line.strip() for line in page.inner_text("#box").rstrip("\n").split("\n")] == POST.split("\n")
        assert page.evaluate("sent") == 0
        out = plugin.type_page(_ref(out["elements"][0]["name"]), "One\nTwo", clear=True, conv_id="c")
        assert out["ok"] and page.inner_text("#box").split() == ["One", "Two"]


def test_lost_line_breaks_are_an_error(monkeypatch, tmp_path) -> None:
    eats = PAGE.replace("e.preventDefault(); sent++; }", "}  if (e.key === 'Enter') e.preventDefault();")
    with _site(monkeypatch, tmp_path, eats):
        out = plugin.type_page(_ref("Post text"), POST, conv_id="c")
        assert out["ok"] is False and "line breaks" in out["error"]


@pytest.mark.parametrize("button", ["", "Made on the fly"])
def test_a_picture_of_the_chat_goes_into_the_page(monkeypatch, tmp_path, button: str) -> None:
    (tmp_path / "duck.png").write_bytes(PNG)
    with _site(monkeypatch, tmp_path) as (page, choosers):
        out = plugin.attach_page("duck.png", ref=_ref(button) if button else "", conv_id="c")
        assert out["ok"] and out["done"] == "attached duck.png", out
        page.wait_for_function("got.length === 1")
        assert page.evaluate("got[0]") == ["duck.png", "image/png", len(PNG), PNG[300]]
        assert choosers == []
        # The page is as it was: the person's own click opens the PC's file window again.
        assert page.evaluate("typeof __duckyPick") == "undefined"
        with page.expect_file_chooser():
            page.click("text=Label")


def test_a_button_that_takes_no_file_says_so(monkeypatch, tmp_path) -> None:
    (tmp_path / "duck.png").write_bytes(PNG)
    (tmp_path / "duck.mp4").write_bytes(b"\0\0\0\x20ftypisom" + b"\0" * 50)
    with _site(monkeypatch, tmp_path) as (page, _):
        assert "didn't open a file box" in plugin.attach_page("duck.png", ref=_ref("Nothing"), conv_id="c")["error"]
        assert "no box for this kind" in plugin.attach_page("duck.mp4", conv_id="c")["error"]  # it takes pictures
        assert page.evaluate("got.length") == 0


def test_only_pictures_and_videos_of_this_chat_can_leave_the_pc(monkeypatch, tmp_path) -> None:
    chat = tmp_path / "chat"
    chat.mkdir()
    (tmp_path / "other.png").write_bytes(PNG)
    (chat / "keys.png").write_text("API_KEY=1")
    api = types.ModuleType("backend.plugin_api")
    api.chat_attachments_dir = lambda conv_id: chat
    monkeypatch.setitem(sys.modules, "backend", types.ModuleType("backend"))
    monkeypatch.setitem(sys.modules, "backend.plugin_api", api)
    for path in ("../other.png", str(tmp_path / "other.png"), "", "none.png"):
        assert "Only a picture or video in this chat" in plugin._chat_media(path, "c")[3], path
    assert "isn't a PNG" in plugin._chat_media("keys.png", "c")[3]
    assert plugin._chat_media("keys.png", "")[3]
    monkeypatch.setattr(plugin, "_MEDIA_MAX", 4)
    assert "larger than" in plugin._chat_media("keys.png", "c")[3]
