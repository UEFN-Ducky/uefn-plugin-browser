"use strict";

/* ── The shield button: the ad and tracker blocker, on or off per site ── */

(() => {
  const style = document.createElement("style");
  style.textContent = `
#shield { position: relative; color: #4ade80; }
#shield.off { color: inherit; opacity: 0.55; }
#toolbar #shield[hidden] { display: none; }
#shield-count { position: absolute; top: 0; right: -2px; min-width: 14px; padding: 0 3px; border-radius: 7px;
  background: #166534; color: #fff; font-size: 9px; line-height: 14px; text-align: center; pointer-events: none; }
#shield-count:empty, #shield.off #shield-count { display: none; }
`;
  document.head.appendChild(style);
})();

/** The app's answer to a new list comes once its rules are in; a page reloaded before that
 *  loads with the old ones. A slow app still gets its reload. */
const SHIELD_WAIT_MS = 2000;
/** The sites the blocker is off for, as ui/boot.js saved them. */
let shieldOff = [];
let shieldBusy = false;

/** The site of the page on screen, as the shield list keeps it (no `www.`), or "". */
function shieldSite() {
  try {
    const u = new URL(currentUrl);
    return /^https?:$/.test(u.protocol) ? u.hostname.replace(/^www\./, "").toLowerCase() : "";
  } catch (_) {
    return "";
  }
}

/** `state.shield`: `on` and `off` are the app's built-in rules, which say nothing of how many
 *  requests they stopped; `basic` is the older blocker, which counts. */
function paintShield(state) {
  const s = state || {};
  if (typeof s.shield !== "string") return paintCountedShield(s.blocked);
  const site = shieldSite();
  // The list, not the state: it changes the moment the button is clicked, the state on reload.
  const off = site ? shieldOff.includes(site) : s.shield === "off";
  const basic = s.shield === "basic";
  const blocked = basic && typeof s.blocked === "number" ? s.blocked : 0;
  els.shield.hidden = false;
  els.shield.classList.toggle("off", off);
  els.shield.disabled = !site;
  els.shieldCount.textContent = blocked > 0 ? String(blocked > 99 ? "99+" : blocked) : "";
  const said = !site ? "Ad and tracker blocking"
    : off ? `Allowed on ${site}. Click to block them again.`
    : basic ? `${blocked > 0 ? blocked : "No"} ads and trackers blocked on this page. Click if this site doesn't work right.`
    : "Ads and trackers are blocked here. Click if this site doesn't work right.";
  els.shield.title = basic && site ? "Basic blocking. " + said : said;
}

/** An app from before `state.shield`: the count is all it says. */
function paintCountedShield(blocked) {
  const site = shieldSite();
  const off = !!site && shieldOff.includes(site);
  // An app without the blocker sends no count: no button that does nothing.
  els.shield.hidden = typeof blocked !== "number";
  els.shield.classList.toggle("off", off);
  els.shield.disabled = !site;
  els.shieldCount.textContent = blocked > 0 ? String(blocked > 99 ? "99+" : blocked) : "";
  els.shield.title = !site ? "Ad and tracker blocking"
    : off ? `Ads and trackers allowed on ${site}. Click to block them again.`
    : `${blocked > 0 ? blocked : "No"} ads and trackers blocked on this page. Click if ${site} doesn't work right.`;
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

els.shield.addEventListener("click", async () => {
  const site = shieldSite();
  const tab = activeTab;
  if (!site || shieldBusy) return;
  shieldBusy = true;
  const off = !shieldOff.includes(site);
  shieldOff = off ? [...shieldOff, site] : shieldOff.filter((h) => h !== site);
  const t = tabById(tab);
  paintShield(Object.assign({}, t && t.state, { blocked: 0 }));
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
});
