"use strict";

/* Pages nobody looked at for a while give their memory back. The tab stays in the strip with
   its address and title (asleep), and a click loads it again (activateTab). Measured: one page
   left of five took private memory from about 1,400 MB to 574 MB. */

const SLEEP_EVERY_MS = 60 * 1000;
/** A page that said no (or an app without `can_sleep`) is asked again after this long. */
const SLEEP_ASK_AGAIN_MS = 10 * 60 * 1000;
const SLEEP_HOUR_MS = 60 * 60 * 1000;
/** More loaded pages than this: the longest unused ones go first, however recent. */
const SLEEP_KEEP_LOADED = 12;

function noteShown(tab, now = Date.now()) {
  if (tab) tab.shownAt = now;
}

/** Hours from the settings: 1 unless set, 0 means never. */
function sleepAfterMs() {
  const hours = settings.sleepAfter;
  return (typeof hours === "number" && hours >= 0 ? hours : 1) * SLEEP_HOUR_MS;
}

/** A page that may go now, before asking it. A popup keeps its page: its opener talks to it. */
function maySleep(t, now) {
  return !t.asleep && !t.loading && !t.popup && !t.sleepAsking && t.id !== activeTab
    && !(t.sleepAskedAt && now - t.sleepAskedAt < SLEEP_ASK_AGAIN_MS);
}

/** The pages to ask this round, longest unused first. */
function sleepCandidates(now) {
  const after = sleepAfterMs();
  if (!after || isPrivate) return [];
  const loaded = tabs.filter((t) => !t.asleep);
  // A page shown before this script heard of it counts from now, never from the start of time.
  for (const t of loaded) if (!t.shownAt || t.id === activeTab) t.shownAt = now;
  const byAge = loaded.filter((t) => maySleep(t, now)).sort((a, b) => a.shownAt - b.shownAt);
  const over = Math.max(0, loaded.length - SLEEP_KEEP_LOADED);
  return byAge.filter((t, i) => i < over || now - t.shownAt > after);
}

async function askToSleep(t, now) {
  t.sleepAsking = true;
  let answer = null;
  try {
    answer = await call("browser.command", { tab: t.id, command: "can_sleep" });
  } catch (_) {
    answer = null;
  }
  t.sleepAsking = false;
  // The person may have opened or closed it, or it started loading, while the app thought.
  if (tabById(t.id) !== t || t.asleep || t.loading || t.id === activeTab) return;
  if (answer && answer.ok === true && answer.sleep === true) putToSleep(t);
  else t.sleepAskedAt = now;
}

/** One round; `now` can be given so a test needs no waiting. */
function sleepCheck(now = Date.now()) {
  return Promise.all(sleepCandidates(now).map((t) => askToSleep(t, now)));
}

function putToSleep(t) {
  call("browser.close", { tab: t.id }).catch(() => {});
  t.asleep = true;
  t.loading = false;
  t.sleepAskedAt = 0;
  renderTabs();
}

setInterval(() => {
  sleepCheck().catch(() => {});
}, SLEEP_EVERY_MS);
