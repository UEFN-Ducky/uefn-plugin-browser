"use strict";
/* The Browser window's pages over a restart: what is saved of them (ui/boot.js writes it), how
   they come back, and how this page starts. Runs beside index.html and uses its names. */

/** The saved pages were read. Until then this window saves nothing: the homepage it opened
 *  meanwhile (`filler`) would take their place. */
let restored = false;
let filler = "";
let lastSaid = "";
const RESTORE_WAIT_MS = 5000;
/** A longer address is no page to come back to (a sign-in passing its data along). */
const LINK_MAX = 4000;
/** This start of the page; another account's sign-in begins a new one and the old one stops. */
let startNo = 0;

/** What of a tab is kept for the next start: its web address or our settings, never an
 *  extension's page (it may be gone by then). */
function noteLink(t) {
  if (isExtensionTab(t)) t.link = "";
  else if ((/^https?:/i.test(t.url) || SETTINGS_URL.test(t.url)) && t.url.length <= LINK_MAX) t.link = t.url;
}

/** Tell ui/boot.js what is open here, to save it. No page left: it forgets this window. */
function saveWindow() {
  if (!myTab || !restored || isPrivate) return;
  tabs.forEach(noteLink);
  // A sign-in window closes itself: after a restart it would only ask again.
  const pages = tabs.filter((t) => t.link && !t.popup);
  const shown = tabById(activeTab);
  const active = shown && shown.popup ? shown.opener : activeTab;
  const value = pages.length
    ? { tabs: pages.map((t) => ({ id: t.id, url: t.link, title: String(t.title || "").slice(0, 200) })), active }
    : null;
  const said = JSON.stringify(value);
  if (said === lastSaid) return;
  lastSaid = said;
  parent.postMessage({ channel: BOOT, type: "window-state", tab: myTab, value }, "*");
}

function note(text) {
  const el = document.getElementById("savenote");
  el.textContent = text;
  el.title = text;
}

/** Another account's windows from now on. Its own pages stay (`keep`: they were opened while
 *  nobody was signed in) or close with the account they belong to. */
async function accountChanged(keep) {
  restored = false;
  lastSaid = "";
  filler = "";
  note("");
  hideOver();
  if (!keep) {
    hideOwn();
    const gone = tabs.splice(0).filter((t) => !t.asleep);
    activeTab = "";
    renderTabs();
    await Promise.all(gone.map((t) => call("browser.close", { tab: t.id }).catch(() => {})));
  }
  boot(0);
}

/** The window as it was: its saved pages first, asleep until shown (one page loads, not every
 *  one), then what is open now. `panes`: native pages still there after a reload. */
function restoreTabs(saved, panes) {
  const open = new Map(panes.map((p) => [subOf(p.pane_id), {
    id: subOf(p.pane_id), url: p.url || "", title: p.title || "", loading: !!p.loading, state: p,
  }]));
  for (const t of tabs) open.set(t.id, t);
  const all = new Map();
  for (const s of (saved && saved.tabs) || []) {
    if (!s || !TAB_ID.test(String(s.id))) continue;
    const url = String(s.url || "");
    if (EXTENSION_URL.test(url) || (OWN_URL.test(url) && !SETTINGS_URL.test(url))) continue;
    all.set(s.id, open.get(s.id)
      || { id: s.id, url, title: String(s.title || ""), loading: false, asleep: true });
  }
  for (const [id, t] of open) if (!all.has(id)) all.set(id, t);
  tabs.splice(0, tabs.length, ...all.values());
}

/** This window's saved pages (null: none). The sites the blocker is off for come along and go
 *  to the launcher before a page opens: it forgets them when Ducky closes. */
async function loadSaved() {
  const answer = await askBoot("load");
  takeProfiles(answer);
  // A private window has no saved pages; the shield list it still needs.
  const saved = isPrivate ? null : answer.window;
  setShield(answer.shield);
  await sendShield();
  return saved;
}

/** The saved pages couldn't be read at the start: until they can, ask again. */
async function restoreLater(start = startNo, wait = 2000) {
  if (restored || start !== startNo) return;
  try {
    const saved = await loadSaved();
    if (restored || start !== startNo) return;
    restored = true;
    note("");
    restoreTabs(saved, []);
    // The homepage opened in their place goes, unless the person went on from it or types there.
    const spare = saved && tabById(filler);
    filler = "";
    if (spare && !(spare.state || {}).can_back && !urlFocused) {
      if (activeTab === spare.id) activateTab(tabById(saved.active) ? saved.active : tabs[0].id);
      closeTab(spare.id);
    }
    renderTabs();
  } catch (err) {
    if (start !== startNo) return;
    note(err.message.replace(/\.?$/, ".") + " Your saved tabs come back by themselves.");
    setTimeout(() => restoreLater(start, Math.min(wait * 1.5, 10000)), wait);
  }
}

let adoptAsked = false;
let startedOnce = false; // boot() showed this window's first page

async function boot(attempt, since = Date.now(), start = ++startNo) {
  try {
    closeSuggest();
    closeSiteInfo();
    // Lift any stuck cover from a previous tab session.
    if (uiCovered) setUiCover(false);
    await loadPrefs();
    // Reload / remount: reattach to the page tabs still open on the host.
    const open = await call("browser.tabs", {});
    if (open && open.ok === false) throw new Error(open.error || "browser panes unavailable");
    if (open && typeof open.tab === "string" && open.tab) setMyTab(open.tab);
    const there = ((open && open.panes) || []).filter((p) => TAB_ID.test(subOf(p.pane_id)));
    // An extension's window left from before the reload: its frame here is gone.
    if (there.some((p) => subOf(p.pane_id) === EXTENSION_PANE)) call("browser.close", { tab: EXTENSION_PANE }).catch(() => {});
    const panes = there.filter((p) => subOf(p.pane_id) !== EXTENSION_PANE);
    panes.sort((a, b) => (subOf(a.pane_id) < subOf(b.pane_id) ? -1 : 1));
    if (!restored) {
      let saved = null;
      let why = "";
      try {
        if (myTab) saved = await within(since + RESTORE_WAIT_MS - Date.now(), loadSaved());
        else why = "no tab"; // an app before `browser.tabs` named it: loadTab learns it
      } catch (err) {
        // Not "nothing saved": asked again, then the Browser starts without them (restoreLater).
        if (Date.now() - since < RESTORE_WAIT_MS) throw err;
        why = err.message;
      }
      if (start !== startNo) return;
      restored = !why;
      const had = !!activeTab;
      restoreTabs(saved, panes);
      if (!tabs.length) {
        const id = openTab(homepage || HOMEPAGE_DEFAULT);
        if (why) filler = id;
      } else if (had) {
        renderTabs();
      } else {
        const shown = panes.find((p) => p.visible);
        const pick = (shown && subOf(shown.pane_id)) || (saved && tabById(saved.active) ? saved.active : tabs[tabs.length - 1].id);
        for (const t of tabs) if (!t.asleep) call("browser.open", { tab: t.id, url: "" }).catch(() => {});
        activateTab(pick);
      }
      if (why && myTab) restoreLater();
    }
    startedOnce = true;
    askAdopt();
    // Second tick after layout — first rect is often 0×0 and left the pane invisible.
    requestAnimationFrame(() => {
      placeAgain();
      setTimeout(placeAgain, 100);
    });
  } catch (err) {
    if (start !== startNo) return;
    if (attempt < 20) {
      setTimeout(() => boot(attempt + 1, since, start), 500);
    } else if (!/Windows/i.test(navigator.userAgent)) {
      showProblem("The Browser tab works on Windows only for now.");
    } else {
      showProblem("Browser pane unavailable — update UEFN Ducky to a build with native browser panes. (" +
        (err && err.message ? err.message : "no bridge") + ")");
    }
  }
}
