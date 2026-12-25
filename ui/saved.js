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

const NOTE_SHOW_MS = 20000;
/** One line above the page. It takes room from the page: a native page hides what is under it. */
const noteLine = document.createElement("div");
let noteTimer = 0;
const oldNote = document.getElementById("savenote"); // it had its place in the tab strip
if (oldNote) oldNote.remove();
noteLine.id = "savenote";
noteLine.setAttribute("role", "status");
els.content.before(noteLine);

/** Say `text` there, with a button when there is something to do ({label, run}); "" takes it away.
 *  Without a button it goes by itself. */
function note(text, action = null) {
  clearTimeout(noteTimer);
  if (!text && !noteLine.firstChild) return;
  noteLine.replaceChildren();
  if (text) {
    const words = document.createElement("span");
    words.textContent = text;
    noteLine.append(words);
    if (action) noteLine.append(noticeButton(action.label, action.run, false));
    else noteTimer = setTimeout(() => note(""), NOTE_SHOW_MS);
  }
  placeAgain();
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
    shieldSent = false;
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

/** This window's saved pages (null: none). A private window has none. */
async function loadSaved() {
  const answer = await askBoot("load");
  return isPrivate ? null : answer.window;
}

/** When this window began to wait for its saved pages. */
let waitingSince = 0;
let restoreTimer = 0;
let restoreTurn = 0; // "Try again" starts a new round: the one before it stops

/** The saved pages aren't here yet: ask until they are. Nothing is said of it for a while, and
 *  never where ui/boot.js doesn't run (a window of its own in an older app). `asked`: a question
 *  already on its way. `guess`: the tab shown without knowing which one was on screen. */
async function restoreLater(start = startNo, wait = 2000, asked = null, guess = "") {
  clearTimeout(restoreTimer);
  const turn = ++restoreTurn;
  const stale = () => restored || start !== startNo || turn !== restoreTurn;
  if (stale()) return;
  if (!waitingSince) waitingSince = Date.now();
  try {
    const saved = await (asked || loadSaved());
    if (stale()) return;
    restored = true;
    note("");
    restoreTabs(saved, []);
    // The homepage opened in their place goes, unless the person went on from it or types there.
    const spare = saved && tabById(filler);
    filler = "";
    if (spare && !(spare.state || {}).can_back && !urlFocused) {
      if (activeTab === spare.id) activateTab(tabById(saved.active) ? saved.active : tabs[0].id);
      closeTab(spare.id);
    } else if (guess && activeTab === guess && saved && saved.active !== guess && tabById(saved.active)) {
      activateTab(saved.active);
    }
    renderTabs();
  } catch (err) {
    if (stale()) return;
    if (helperHeard && Date.now() - waitingSince > SAY_AFTER_MS) {
      note("Your saved tabs can't be opened yet. " + err.message.replace(/\.?$/, "."), {
        label: "Try again",
        run: () => {
          note("");
          restoreLater();
        },
      });
    }
    restoreTimer = setTimeout(() => restoreLater(start, Math.min(wait * 1.5, 10000), null, guess), wait);
  }
}

/* ── The first picture ── */

/** Nothing half-drawn is shown before it, but nobody looks at an empty panel for longer. */
const FIRST_PICTURE_MS = 300;
const SAY_AFTER_MS = 30000;
/** ui/boot.js said something: it runs in this window. */
let helperHeard = false;

const firstStyle = document.createElement("style");
firstStyle.textContent = "#app.is-starting > #tabstrip, #app.is-starting > #toolbar { visibility: hidden; }";
document.head.append(firstStyle);
els.app.classList.add("is-starting");
setTimeout(firstPicture, FIRST_PICTURE_MS);

function firstPicture() {
  els.app.classList.remove("is-starting");
}

/** The page that was on screen when the window went away, if the app can tell: the one it shows,
 *  or the only one it hid itself (a page hidden for another tab says something else). */
function shownPane(panes) {
  const mine = panes.filter((p) => p.visible);
  if (!mine.length) mine.push(...panes.filter((p) => /^(covered_by|ui_cover|panel_hidden|tab_off_screen)/.test(p.hidden_why || "")));
  if (panes.length === 1) return panes[0];
  return mine.length === 1 ? mine[0] : null;
}

/** The pages still open in the app (this window moved, or only this page loaded again), drawn as
 *  they are. An open without an address loads nothing: it brings the page into this window. */
function drawOpen(panes, id) {
  restoreTabs(null, panes);
  for (const t of tabs) if (!t.asleep) call("browser.open", { tab: t.id, url: "" }).catch(() => {});
  activateTab(id);
  firstPicture();
}

let adoptAsked = false;
let startedOnce = false; // boot() showed this window's first page

function started() {
  startedOnce = true;
  firstPicture();
  askAdopt();
  // Second tick after layout — first rect is often 0×0 and left the pane invisible.
  requestAnimationFrame(() => {
    placeAgain();
    setTimeout(placeAgain, 100);
  });
}

async function boot(attempt, since = Date.now(), start = ++startNo) {
  try {
    closeSuggest();
    closeSiteInfo();
    // Lift any stuck cover from a previous tab session.
    if (uiCovered) setUiCover(false);
    if (!attempt) waitingSince = since;
    const prefs = loadPrefs();
    // Reload / remount: reattach to the page tabs still open on the host.
    const open = await call("browser.tabs", {});
    if (open && open.ok === false) throw new Error(open.error || "browser panes unavailable");
    if (start !== startNo) return;
    if (open && typeof open.tab === "string" && open.tab) setMyTab(open.tab);
    const there = ((open && open.panes) || []).filter((p) => TAB_ID.test(subOf(p.pane_id)));
    // An extension's window left from before the reload: its frame here is gone.
    if (there.some((p) => subOf(p.pane_id) === EXTENSION_PANE)) call("browser.close", { tab: EXTENSION_PANE }).catch(() => {});
    const panes = there.filter((p) => subOf(p.pane_id) !== EXTENSION_PANE);
    panes.sort((a, b) => (subOf(a.pane_id) < subOf(b.pane_id) ? -1 : 1));
    if (restored) {
      await prefs;
      return started();
    }
    const asked = myTab ? loadSaved() : null; // an app before `browser.tabs` named it: loadTab learns it
    if (asked) asked.catch(() => {});
    if (panes.length && !activeTab) {
      for (const p of panes) shieldKnown.add(subOf(p.pane_id));
      const shown = shownPane(panes);
      const saved = shown || !asked ? null : await within(FIRST_PICTURE_MS, asked).catch(() => null);
      if (start !== startNo) return;
      if (!activeTab) {
        const known = panes.some((p) => saved && subOf(p.pane_id) === saved.active) ? saved.active : "";
        const id = shown ? subOf(shown.pane_id) : known || subOf(panes[panes.length - 1].pane_id);
        drawOpen(panes, id);
        started();
        if (asked) restoreLater(start, 2000, asked, shown || known ? "" : id);
        return;
      }
    }
    await prefs;
    let saved = null;
    let why = "";
    try {
      if (asked) saved = await within(since + RESTORE_WAIT_MS - Date.now(), asked);
      else why = "no tab";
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
      activateTab(saved && tabById(saved.active) ? saved.active : tabs[tabs.length - 1].id);
    }
    if (why && myTab) restoreLater(start);
    started();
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

/* ── What ui/boot.js says without being asked ── */

/** Pages the app opened with the blocker's list already known: they need no second load. */
const shieldKnown = new Set();
let shieldSent = false;

/** The sites the blocker is off for go to the launcher, which forgets them when Ducky closes. A
 *  page of such a site that was faster than the list loads once more, now with the blocker off. */
async function startShield(off) {
  const late = shieldSent ? [] : tabs.filter((t) => !t.asleep && !isOwn(t) && !shieldKnown.has(t.id)).map((t) => t.id);
  shieldSent = true;
  setShield(off);
  await Promise.race([sendShield(), new Promise((done) => setTimeout(done, SHIELD_WAIT_MS))]);
  for (const id of late) {
    const t = tabById(id);
    if (t && !t.asleep && shieldOff.includes(hostnameOf(t.url).toLowerCase())) {
      call("browser.command", { tab: id, command: "reload" }).catch(() => {});
    }
  }
}

window.addEventListener("message", (ev) => {
  const d = ev.data;
  if (!d || d.channel !== BOOT || ev.source !== parent) return;
  helperHeard = true;
  if (d.type === "shield" && d.start === true) startShield(d.off);
});
