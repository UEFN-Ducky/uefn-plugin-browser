"use strict";

/* What the page area says: a page that fails or waits, locked logins, a downloaded program,
 * and the one-time offer to lock logins with Windows Hello. */

const DOWNLOAD_SHOW_MS = 20000;
/** How often a finished page may ask whether a sign-in was kept, until the offer was made. */
const OFFER_EVERY_MS = 30000;
const LOCK_ICON = '<svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">'
  + '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 018 0v3"/></svg>';

(function addNoticeStyle() {
  const style = document.createElement("style");
  style.textContent = `
  #notice { flex-direction: column; gap: 10px; }
  #notice .notice-title { display: flex; align-items: center; gap: 8px; }
  #notice.note .notice-title, #notice.locked .notice-title { color: var(--fg); font-size: 14px; }
  #notice .notice-line { max-width: 440px; }
  #notice .notice-error { color: var(--red); }
  #notice .notice-icon { color: var(--accent); line-height: 0; }
  #notice .notice-buttons { display: flex; flex-wrap: wrap; justify-content: center; gap: 8px; margin-top: 4px; }
  .notice-btn { padding: 6px 12px; border: 1px solid var(--border); border-radius: 6px; background: var(--btn-bg);
    color: var(--fg); font: inherit; cursor: pointer; }
  .notice-btn:hover:not(:disabled) { background: var(--btn-hover); }
  .notice-btn:disabled { opacity: 0.5; cursor: default; }
  .notice-btn.main { background: var(--btn-pressed); border-color: var(--accent); }
  .notice-spin { flex: 0 0 auto; width: 12px; height: 12px; border: 2px solid var(--border-light);
    border-top-color: var(--accent); border-radius: 50%; animation: notice-spin 0.9s linear infinite; }
  @keyframes notice-spin { to { transform: rotate(360deg); } }
  #download-bar, #lock-offer { flex: 0 0 auto; display: flex; align-items: center; gap: 10px; padding: 7px 10px; font-size: 12px; }
  #download-bar { background: var(--warn-dim); border-bottom: 1px solid var(--warn); color: var(--fg); }
  #lock-offer { background: var(--panel-header); border-top: 1px solid var(--border); }
  #app > #savenote { flex: 0 0 auto; align-self: stretch; display: flex; align-items: center; gap: 10px; margin: 0; padding: 7px 10px;
    background: var(--panel-header); border-bottom: 1px solid var(--border); color: var(--fg); font-size: 12px; white-space: normal; }
  #app > #savenote:empty { display: none; }
  #download-bar > span, #lock-offer > span, #savenote > span { flex: 1 1 auto; min-width: 0; }
  .notice-close { border: none; background: transparent; color: inherit; font-size: 15px; line-height: 1; padding: 0 4px; cursor: pointer; }
  `;
  document.head.append(style);
})();

/** What #notice shows now: it is built again only when this changes, or a click between the
 *  press and the release of the mouse is lost (pages send state all the time). */
let noticeKey = "";
/** A login action waits for its answer: its buttons are off meanwhile. */
let noticeBusy = false;
let noticeError = "";
/** The tab whose "Windows Hello was reset" screen got Not now. */
let noticeGoneLater = "";
let downloadBar = null; // { tab, el, timer }
let offerDone = false;
let offerAskedAt = 0;

/** The notice of the tab on screen, from its state. Other tabs paint when they are shown. */
function paintNotice(tab) {
  if (!tab || tab.id !== activeTab) return;
  if (downloadBar && downloadBar.tab !== tab.id) closeDownload();
  if (isOwn(tab)) return ownPageOf(tab.url) ? showNotice("", "") : showNotice("failed", "There is no such page.");
  const s = tab.state || {};
  if (!s.locked) {
    noticeError = "";
    noticeGoneLater = "";
  }
  if (s.locked) paintLocked(tab.id, s);
  else if (s.failed) showNotice("failed", String(s.failed));
  else if (s.note) showNotice("note", String(s.note));
  else if (s.ready) showNotice("", "");
  else showNotice("note", "Opening the page…");
  if (s.ready && !s.locked && !s.failed) offerLock();
}

/** A failed notice of the page's own (an address that couldn't be opened), not in the state. */
function showProblem(text) {
  showNotice("failed", String(text || "Something went wrong."));
}

function paintAgain() {
  paintNotice(tabById(activeTab));
}

/** kind: "failed", "note" (calm, a moving mark), "locked", or "" for nothing. */
function showNotice(kind, title, lines = [], buttons = []) {
  const key = JSON.stringify([kind, title, lines, buttons.map((b) => b.label), noticeBusy]);
  if (key === noticeKey) return;
  noticeKey = key;
  const box = els.notice;
  box.className = kind || "hidden";
  box.replaceChildren();
  if (!kind) return;
  if (kind === "locked") {
    const icon = document.createElement("div");
    icon.className = "notice-icon";
    icon.innerHTML = LOCK_ICON;
    box.append(icon);
  }
  const head = document.createElement("div");
  head.className = "notice-title";
  if (kind === "note") {
    const spin = document.createElement("span");
    spin.className = "notice-spin";
    head.append(spin);
  }
  head.append(title);
  box.append(head);
  for (const line of lines.filter(Boolean)) {
    const el = document.createElement("div");
    el.className = "notice-line" + (line === noticeError ? " notice-error" : "");
    el.textContent = line;
    box.append(el);
  }
  if (!buttons.length) return;
  const row = document.createElement("div");
  row.className = "notice-buttons";
  buttons.forEach((b, i) => row.append(noticeButton(b.label, b.run, i === 0)));
  box.append(row);
}

function noticeButton(label, run, main) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "notice-btn" + (main ? " main" : "");
  btn.textContent = label;
  btn.disabled = noticeBusy;
  btn.addEventListener("click", run);
  return btn;
}

/* ── Locked logins: a locked door, never lost logins ── */

function paintLocked(id, s) {
  const why = String(s.locked_why || "");
  const privateWindow = { label: "Open a private window", run: openPrivateWindow };
  if (s.locked === "unlocking") return showNotice("locked", "Answer Windows Hello…");
  // Being locked or deleted right now: the app says which.
  if (s.locked === "busy") return showNotice("note", why || "One moment…");
  if (s.locked === "gone") {
    if (noticeGoneLater === id) return showNotice("locked", "These saved logins stay closed.", [], [privateWindow]);
    return showNotice("locked", "Windows Hello was reset, so these saved logins can't be opened any more", [noticeError], [
      { label: "Start fresh", run: () => askLogins("fresh") },
      { label: "Not now", run: () => { noticeGoneLater = id; paintAgain(); } },
    ]);
  }
  if (s.locked === "blocked") {
    const pin = /camera/i.test(why) ? "You can use your PIN." : "";
    return showNotice("locked", why || "Windows Hello can't be used right now.", [pin, noticeError], [
      { label: "Try again", run: () => askLogins("unlock") },
      privateWindow,
    ]);
  }
  showNotice("locked", "Your logins are locked", [why, noticeError], [
    { label: "Unlock", run: () => askLogins("unlock") },
    privateWindow,
  ]);
}

function openPrivateWindow() {
  askBoot("private-window").catch((err) => note(err.message));
}

/** The app moves the tab's state on (unlocking, then open or locked again): that repaints.
 *  Hello can take longer than a page call waits, so no answer is no error; a "no" is none either. */
async function askLogins(action) {
  noticeBusy = true;
  noticeError = "";
  paintAgain();
  let res = null;
  try {
    res = await call("browser.logins", { action });
  } catch (_) {
    res = null;
  }
  noticeBusy = false;
  if (res && res.ok === false && res.error && res.error !== "cancelled") {
    noticeError = "That didn't work: " + res.error;
  }
  paintAgain();
}

/* ── The one-time offer to lock logins, after the first sign-in kept ── */

function offerWanted() {
  return !offerDone && !isPrivate && !settings.logins && settings.lockOffered !== true;
}

async function offerLock() {
  if (!offerWanted() || Date.now() - offerAskedAt < OFFER_EVERY_MS) return;
  offerAskedAt = Date.now();
  let st;
  try {
    st = await call("browser.logins", { action: "state" });
  } catch (_) {
    return;
  }
  if (!st || st.ok === false || !st.kept || st.hello !== "" || !offerWanted()) return;
  showOffer();
}

/** Remembered as soon as it shows: closing Ducky without an answer doesn't bring it back. */
function showOffer() {
  offerDone = true;
  settings.lockOffered = true;
  call("prefs.set", { id: "lockOffered", value: true }).catch(() => {});
  const card = document.createElement("div");
  card.id = "lock-offer";
  card.setAttribute("role", "status");
  const text = document.createElement("span");
  text.textContent = "Lock your logins with Windows Hello while Ducky is closed?";
  const close = () => {
    card.remove();
    placeAgain();
  };
  const yes = noticeButton("Turn on", () => {
    close();
    openSettings("logins");
  }, true);
  const no = noticeButton("No thanks", close, false);
  card.append(text, yes, no);
  els.content.after(card);
  placeAgain();
}

/* ── A downloaded program ── */

function tabOfPane(paneId) {
  const s = String(paneId || "");
  const i = s.indexOf("::");
  return i >= 0 ? s.slice(i + 2) : "";
}

function siteOfUrl(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch (_) {
    return "";
  }
}

/** A bar above the page when the tab on screen saved a program. It takes room from the page. An
 *  app that says how far a download is has it in the list too (ui/downloads.js), and the bar comes
 *  once for each file. An older one sends the name alone, when it begins. */
function noteDownload(event) {
  if (!event) return;
  const first = event.id && event.state ? window.downloadChanged(event) : true;
  if (!first || !event.program) return;
  const id = tabOfPane(event.pane_id);
  if (!id || id !== activeTab) return;
  closeDownload();
  const t = tabById(id);
  const site = siteOfUrl((t && t.url) || currentUrl) || "the site it came from";
  const bar = document.createElement("div");
  bar.id = "download-bar";
  bar.setAttribute("role", "alert");
  const text = document.createElement("span");
  text.textContent = `${String(event.name || "This file")} is a program. Open it only if you trust ${site}.`;
  const x = document.createElement("button");
  x.type = "button";
  x.className = "notice-close";
  x.setAttribute("aria-label", "Close");
  x.textContent = "×";
  x.addEventListener("click", closeDownload);
  bar.append(text, x);
  els.content.before(bar);
  downloadBar = { tab: id, el: bar, timer: setTimeout(closeDownload, DOWNLOAD_SHOW_MS) };
  placeAgain();
}

function closeDownload() {
  if (!downloadBar) return;
  clearTimeout(downloadBar.timer);
  downloadBar.el.remove();
  downloadBar = null;
  placeAgain();
}
