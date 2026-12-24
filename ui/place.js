"use strict";

/* ── Where the native page sits over this panel ── */

let lastRectKey = "";

/** The address bar's list, the site-info bubble and what showOver put there, where they are
 *  open over the page. */
function popupHoles() {
  return [suggestOpen && els.suggest, siteInfoOpen && els.siteInfo, over && over.el]
    .filter(Boolean)
    .map((el) => el.getBoundingClientRect())
    .filter((b) => b.width > 0 && b.height > 0)
    .map((b) => ({ x: b.x, y: b.y, width: b.width, height: b.height }));
}

function reportBounds() {
  // Off screen the app hides the page itself (panel_hidden): telling it more costs calls for nothing.
  // One of our own pages is no native page: nothing to place.
  if (!activeTab || !panelVisible || isOwn(tabById(activeTab))) return;
  const r = els.content.getBoundingClientRect();
  // The native page draws over HTML. An app that cuts holes keeps the page up and shows the
  // address bar's list, the site-info bubble and our menus through holes (Dec 11 2026: focusing the
  // address bar blanked the whole page). An older app: hide the page while they are open, or
  // it sits on top of the suggestions and steals their clicks.
  const visible = hostHoles || (!siteInfoOpen && !urlFocused && !over);
  const holes = hostHoles ? popupHoles() : [];
  const key = activeTab + "," + [r.x, r.y, r.width, r.height, visible ? 1 : 0, ...holes.flatMap((h) => [h.x, h.y, h.width, h.height])]
    .map((n) => Math.round(n * 10)).join(",");
  if (key === lastRectKey) return;
  // Only lock the key after a successful pin — a failed first call used to
  // permanently skip retries at the same size (YouTube in URL, black content).
  lastRectKey = key;
  callTab("browser.bounds", {
    x: r.x,
    y: r.y,
    width: r.width,
    height: r.height,
    visible,
    holes,
  })
    .then((res) => {
      if (!res || res.ok === false) lastRectKey = "";
      else if (res.holes === true && !hostHoles) {
        hostHoles = true;
        placeAgain();
      }
    })
    .catch(() => {
      lastRectKey = "";
    });
}

/** The app may have moved or hidden the page since the last report: say where it goes now. */
function placeAgain() {
  lastRectKey = "";
  reportBounds();
}

const placeWatch = new ResizeObserver(reportBounds);
placeWatch.observe(els.content);
window.addEventListener("resize", reportBounds);

/* ── The app hid the page and nothing puts it back ── */

// Hides the app undoes itself: Ducky UI over the page, a cover, this tab off screen, another
// page shown in its place.
const OWN_HIDES = /^(covered_by|ui_cover|panel_hidden|tab_off_screen|another pane shown)/;
const HEAL_EVERY_MS = 2000;
/** Ducky shows this panel (panel.visibility). Hidden, the page asks the app nothing at all. */
let panelVisible = true;
let lastHeal = 0;

function hiddenByMistake(state) {
  return !!state && state.ok !== false && state.visible === false && !OWN_HIDES.test(String(state.hidden_why || ""));
}

/** Dec 10 2026: another plugin panel showing (a title-bar plugin menu too) or a crashed helper
 * process hid the page, and the app pinned it again only a minute later: a blank Browser tab.
 * Asking for the tab again (no url: nothing navigates) makes the app pin it now. */
function healHiddenPage() {
  const tab = activeTab;
  if (!tab || !panelVisible || siteInfoOpen || urlFocused || over || document.hidden || isOwn(tabById(tab))) return;
  const r = els.content.getBoundingClientRect();
  if (r.width <= 2 || r.height <= 2) return;
  call("browser.state", { tab })
    .then((state) => {
      if (tab !== activeTab || !panelVisible || !hiddenByMistake(state)) return;
      if (Date.now() - lastHeal < HEAL_EVERY_MS) return;
      lastHeal = Date.now();
      placeAgain();
      return call("browser.open", { tab, url: "" });
    })
    .catch(() => {});
}

// A move the resize observer can't see (the panel slid, not resized) is caught within 250 ms.
let placeTimer = 0;
let healTimer = 0;

function watchPlace(on) {
  clearInterval(placeTimer);
  clearInterval(healTimer);
  placeTimer = on ? setInterval(reportBounds, 250) : 0;
  healTimer = on ? setInterval(healHiddenPage, HEAL_EVERY_MS) : 0;
}

/** Back on screen the page may have been hidden by mistake meanwhile: put it back at once, not
 *  at the next tick (the blank tab of Dec 10). */
function onPanelVisibility(visible) {
  panelVisible = visible;
  watchPlace(visible);
  if (!visible) return;
  placeAgain();
  healHiddenPage();
}

window.addEventListener("message", (ev) => {
  const d = ev.data;
  const push = d && d.channel === CHANNEL && d.event;
  if (push && push.type === "panel.visibility") onPanelVisibility(push.visible !== false);
});
watchPlace(true);
