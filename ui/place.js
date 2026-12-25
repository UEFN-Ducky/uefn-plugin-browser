"use strict";

/* ── Where the native page sits over this panel ── */

let lastRectKey = "";

/** Where something of ours in the panel lies at its full size, also while it grows or shrinks. */
function boxOf(el) {
  const app = els.app.getBoundingClientRect();
  return {
    x: app.x + els.app.clientLeft + el.offsetLeft,
    y: app.y + els.app.clientTop + el.offsetTop,
    width: el.offsetWidth,
    height: el.offsetHeight,
  };
}

/** The address bar's list, the site-info bubble and what showOver put there, where they are
 *  open over the page. One that closes keeps its hole until it is gone. */
function popupHoles() {
  return [...new Set([suggestOpen && els.suggest, siteInfoOpen && els.siteInfo, over && over.el, ...leaving.keys()])]
    .filter(Boolean)
    .map(boxOf)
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
  const visible = hostHoles || (!siteInfoOpen && !urlFocused && !over && !leaving.size);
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

/* ── In a focus window the page reaches the window's edges ── */

/** What Ducky says of the window this panel is in. An app from before `panel.window` only has the
 *  window's address, which names a focus window. */
let panelWindow = { focus: /[?&#]focus=/.test(document.referrer), zen: false };
/** The app has a zen mode: it says whether it is on. */
let hostZen = false;

function paintWindow() {
  els.app.classList.toggle("is-flush", panelWindow.focus || panelWindow.zen);
  els.app.classList.toggle("is-zen", panelWindow.zen);
}

function setPanelWindow(w) {
  if (typeof w.focus !== "boolean") return; // an older app's answer to a method it doesn't know
  hostZen = typeof w.zen === "boolean";
  panelWindow = { focus: w.focus, zen: w.zen === true };
  paintWindow();
  placeAgain();
}

/** Asked once at the start. An event that came meanwhile is newer than the answer. */
function askPanelWindow() {
  const before = panelWindow;
  call("window.get")
    .then((w) => { if (w && panelWindow === before) setPanelWindow(w); })
    .catch(() => {});
}

function canZen() {
  return hostZen && panelWindow.focus;
}

function toggleZen() {
  return call("window.zen", { on: !panelWindow.zen });
}

paintWindow();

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
  if (!tab || !panelVisible || siteInfoOpen || urlFocused || over || leaving.size || document.hidden || isOwn(tabById(tab))) return;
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
  if (push && push.type === "panel.window") setPanelWindow(push);
});
watchPlace(true);
