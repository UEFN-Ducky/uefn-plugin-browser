"use strict";

/* ── The ad and tracker blocker, on or off per site: its switch is in the menu (ui/menu.js) ── */

/** The app's answer to a new list comes once its rules are in; a page reloaded before that
 *  loads with the old ones. A slow app still gets its reload. */
const SHIELD_WAIT_MS = 2000;
/** The sites the blocker is off for, as ui/boot.js saved them. */
let shieldOff = [];
let shieldBusy = false;
/** What the page on screen last said of the blocker. */
let shieldState = {};

/** The site of the page on screen, as the shield list keeps it (no `www.`), or "". */
function shieldSite() {
  try {
    const u = new URL(currentUrl);
    return /^https?:$/.test(u.protocol) ? u.hostname.replace(/^www\./, "").toLowerCase() : "";
  } catch (_) {
    return "";
  }
}

/** A new state of the page on screen: an open menu shows it at once. */
function paintShield(state) {
  shieldState = state || {};
  window.dispatchEvent(new CustomEvent("ducky-shield"));
}

/** For the menu's switch: { site, on, count, basic }, or null in an app without the blocker.
 *  `state.shield` `on` and `off` are the app's built-in rules, which say nothing of how many
 *  requests they stopped; `basic` is the older blocker, which counts. An app from before
 *  `state.shield` only sends the count. */
function shieldInfo() {
  const { shield, blocked } = shieldState;
  const says = typeof shield === "string";
  if (!says && typeof blocked !== "number") return null;
  const site = shieldSite();
  // The list, not the state: it changes the moment the switch is pressed, the state on reload.
  const on = site ? !shieldOff.includes(site) : shield !== "off";
  const basic = shield === "basic";
  const counts = (basic || !says) && typeof blocked === "number";
  return { site, on, count: on && counts ? blocked : 0, basic };
}

/** Tell the launcher which sites the blocker is off for. */
function sendShield() {
  return callTab("browser.command", { command: "shield", off: shieldOff }).catch(() => {});
}

function setShield(off) {
  shieldOff = (Array.isArray(off) ? off : []).filter((h) => typeof h === "string");
  const t = tabById(activeTab);
  if (t && t.state) paintShield(t.state);
}

/** Turn the blocker off for the site on screen, or on again, and load the page anew. */
async function toggleShield() {
  const site = shieldSite();
  const tab = activeTab;
  if (!site || shieldBusy) return;
  shieldBusy = true;
  const off = !shieldOff.includes(site);
  shieldOff = off ? [...shieldOff, site] : shieldOff.filter((h) => h !== site);
  paintShield(typeof shieldState.blocked === "number" ? { ...shieldState, blocked: 0 } : shieldState);
  try {
    // The whole saved list comes back, with what other Browser windows turned off.
    const saved = await askBoot("shield", { site, off });
    if (Array.isArray(saved.off)) setShield(saved.off);
  } catch (err) {
    note("This choice couldn't be saved: " + err.message);
  }
  await Promise.race([sendShield(), new Promise((done) => setTimeout(done, SHIELD_WAIT_MS))]);
  shieldBusy = false;
  call("browser.command", { tab, command: "reload" }).catch(() => {});
}
