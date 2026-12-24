"""Everything a person does on a page, in a real browser: hover, drag, double and right click, a spot
in a picture, shortcuts, a list that scrolls, waiting, and parts in shadow roots and frames."""

from __future__ import annotations

import pytest
from test_post import _ref, _site, plugin

PAGE = """<body style="margin:0"><button id="b">Plain</button><div id="menu">Menu<button id="sub" style="display:none">Hidden item</button></div>
<input id="t" aria-label="Text"><input id="p" type="password" aria-label="Secret">
<div id="card" role="button" style="width:80px;height:40px">Card</div><div id="bin" role="button" style="width:80px;height:60px">Bin</div>
<div style="height:60px;overflow:auto" id="list"><div style="height:2000px"><button>In the list</button></div></div>
<div id="host"></div><iframe id="f" style="width:300px;height:80px;border:5px solid" srcdoc="<button onclick=&quot;parent.log.push('frame')&quot;>In the frame</button>"></iframe>
<script>
window.log = [];
menu.onmouseenter = () => { sub.style.display = 'inline'; };
b.ondblclick = () => log.push('double');
b.oncontextmenu = (e) => { e.preventDefault(); log.push('right'); };
card.onmousedown = () => { window.held = true; };
bin.onmouseup = () => { if (window.held) log.push('dropped'); };
t.onkeydown = (e) => { if (e.ctrlKey && e.key === 'Enter') log.push('ctrl+enter'); };
const root = host.attachShadow({mode: 'open'});
root.innerHTML = '<p>Shadow words</p><button>In the shadow</button><input aria-label="Shadow box">';
root.querySelector('button').onclick = () => log.push('shadow');
</script></body>"""


@pytest.fixture
def page(monkeypatch, tmp_path):
    with _site(monkeypatch, tmp_path, PAGE) as (page, _):
        page.frame_locator("#f").locator("button").wait_for()
        yield page


def _log(page) -> list:
    return page.evaluate("log")


def test_mouse(page) -> None:
    assert plugin.click_page(_ref("Plain"), conv_id="c", double=True)["ok"]
    assert plugin.click_page(_ref("Plain"), conv_id="c", button="right")["ok"]
    spot = page.evaluate("(() => { const r = b.getBoundingClientRect(); return [r.x + 5, r.y + 5]; })()")
    assert plugin.click_page(x=spot[0], y=spot[1], conv_id="c", double=True)["done"].startswith("clicked ")
    assert _log(page) == ["double", "right", "double"]
    assert "outside the page" in plugin.click_page(x=9999, y=5, conv_id="c")["error"]
    assert plugin.click_page(conv_id="c")["ok"] is False
    assert "Hidden item" not in str(plugin.look_page(conv_id="c")["elements"])
    menu = page.evaluate("(() => { menu.tabIndex = 0; return 1; })()") and next(
        e["ref"] for e in plugin.look_page(conv_id="c")["elements"] if e["name"].startswith("Menu"))
    assert "Hidden item" in str(plugin.hover_page(menu, conv_id="c")["elements"])


def test_drag(page) -> None:
    refs = {e["name"]: e["ref"] for e in plugin.look_page(conv_id="c")["elements"]}
    assert plugin.drag_page(refs["Card"], refs["Bin"], conv_id="c")["ok"]
    assert _log(page) == ["dropped"]


def test_keys(page) -> None:
    assert plugin.type_page(_ref("Text"), "Mallard", conv_id="c")["ok"]
    assert plugin.press_page("Ctrl+Enter", conv_id="c")["ok"] and _log(page) == ["ctrl+enter"]
    assert plugin.press_page("Ctrl+A", conv_id="c")["ok"] and plugin.press_page("q", conv_id="c")["ok"]
    assert page.input_value("#t") == "q"
    assert "clipboard" in plugin.press_page("Ctrl+V", conv_id="c")["error"]
    assert "isn't a key" in plugin.press_page("Nope", conv_id="c")["error"]
    page.focus("#p")
    assert "person types that" in plugin.press_page("q", conv_id="c")["error"]
    assert page.input_value("#p") == ""
    assert plugin.press_page("ScrollDown", ref=_ref("In the list"), conv_id="c")["ok"]
    page.wait_for_function("list.scrollTop > 0")


def test_shadow_roots_and_frames(page) -> None:
    seen = plugin.look_page(conv_id="c")
    assert "Shadow words" in seen["text"] and "In the frame" in seen["text"]
    assert plugin.click_page(_ref("In the shadow"), conv_id="c")["ok"]
    assert plugin.click_page(_ref("In the frame"), conv_id="c")["ok"]
    assert _log(page) == ["shadow", "frame"]
    assert plugin.type_page(_ref("Shadow box"), "Teal", conv_id="c")["ok"]
    assert page.evaluate("host.shadowRoot.querySelector('input').value") == "Teal"


def test_waiting(page) -> None:
    page.evaluate("setTimeout(() => { b.textContent = 'Upload  done'; }, 700); 0")
    assert plugin.wait_page("upload done", seconds=5, conv_id="c")["ok"]
    assert "never came" in plugin.wait_page("nothing like it", seconds=0.5, conv_id="c")["error"]
    page.evaluate("setTimeout(() => { b.textContent = ''; }, 300); 0")
    assert plugin.wait_page("upload done", gone=True, seconds=5, conv_id="c")["ok"]
