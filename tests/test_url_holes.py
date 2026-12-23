"""Typing in the address bar keeps the page up, run in Edge inside a stand-in for Ducky's window.

Dec 11 2026: focusing the address bar hid the whole page so its suggestion list could show.
An app that cuts popups out of the page (its browser.bounds answers holes: true) gets the
list as a hole instead; an older app still gets the page hidden."""

from __future__ import annotations

from fake_app import ducky


def _bounds_after_focus(holes: bool) -> dict:
    with ducky(holes=holes) as app:
        app.page.wait_for_function("window.__calls.some(c => c.method === 'browser.bounds')")
        app.page.wait_for_timeout(300)
        app.tab().focus("#url")
        app.tab().wait_for_function("document.querySelector('#suggest').classList.contains('is-open')")
        app.page.wait_for_timeout(400)
        return app.calls("browser.bounds")[-1]


def test_the_address_bar_list_is_a_hole_and_the_page_stays() -> None:
    sent = _bounds_after_focus(holes=True)
    assert sent["visible"] is True
    assert len(sent["holes"]) == 1 and sent["holes"][0]["height"] > 0


def test_an_older_app_still_gets_the_page_hidden() -> None:
    sent = _bounds_after_focus(holes=False)
    assert sent["visible"] is False
    assert sent["holes"] == []
