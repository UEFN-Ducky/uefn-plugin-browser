"use strict";

/* ── The agent switches: keep agents out of one page tab, or of this whole window ── */

(() => {
  const style = document.createElement("style");
  style.textContent = `
#toolbar #agents { color: #4ade80; }
#toolbar #agents.off { color: var(--insecure); }
#agents .slash, #agents-window .slash { display: none; }
#agents.off .slash, #agents-window.off .slash { display: inline; }
#agents-window {
  display: inline-flex; align-items: center; gap: 5px; flex: 0 0 auto; height: 22px; margin: 0 2px 3px auto; padding: 0 8px;
  border: 1px solid var(--border); border-radius: 11px; background: transparent; color: var(--text-dim);
  font: inherit; font-size: 11px; white-space: nowrap; cursor: pointer;
}
#agents-window:hover:not(:disabled) { background: rgba(255, 255, 255, 0.07); color: var(--text); }
#agents-window:disabled { opacity: 0.4; cursor: default; }
#agents-window.off { color: var(--insecure); border-color: rgba(255, 180, 180, 0.4); }
.ptab.agents-off .ptab-title::before {
  content: ""; display: inline-block; width: 6px; height: 6px; margin-right: 6px; border-radius: 50%;
  background: var(--insecure); vertical-align: middle;
}
`;
  document.head.appendChild(style);
})();

/** The setting backend/__init__.py reads: page tabs (`<window>::<tab>`) and windows, by comma. */
const AGENTS_OFF = "agentsOff";
const agentsTabButton = document.getElementById("agents");
const agentsWindowButton = document.getElementById("agents-window");
let agentsOff = new Set();
/** One change at a time: each starts from what the one before it saved. */
let agentsSaving = Promise.resolve();

function agentsOffList(value) {
  return new Set((typeof value === "string" ? value : "").split(",").filter(Boolean));
}

function setAgentsOff(value) {
  agentsOff = agentsOffList(value);
  paintAgents();
}

function windowOff() {
  return !!myTab && agentsOff.has(myTab);
}

function tabOff(id) {
  return windowOff() || agentsOff.has(myTab + "::" + id);
}

/** What agents can do with the page on screen while its switch is on. */
function agentsAllowed(state) {
  if (state && state.person_only) return "Agents never use account and payment pages.";
  if (state && state.agents === false) return "Agents ask you before they use this site.";
  return "Agents can use this tab, on the sites you allow.";
}

function paintAgents() {
  const all = windowOff();
  const off = !!activeTab && tabOff(activeTab);
  agentsTabButton.disabled = !myTab || !activeTab || all;
  agentsTabButton.classList.toggle("off", off);
  agentsTabButton.setAttribute("aria-pressed", String(!off));
  agentsTabButton.title = all ? "Agents are off for this whole window. Turn them on beside the tabs."
    : off ? "Agents can't see or use this tab. Click to let them back in."
    : agentsAllowed((tabById(activeTab) || {}).state) + " Click to keep them out of this tab.";
  agentsWindowButton.disabled = !myTab;
  agentsWindowButton.classList.toggle("off", all);
  agentsWindowButton.setAttribute("aria-pressed", String(!all));
  agentsWindowButton.querySelector(".label").textContent = all ? "Agents off" : "Agents on";
  agentsWindowButton.title = all ? "Agents can't see or use any tab in this window. Click to let them back in."
    : "Click to keep agents out of every tab in this window.";
  for (const el of strip.children) el.classList.toggle("agents-off", tabOff(el.dataset.tab));
}

/** Turn agents off (or on again) for a page tab or a window. Shown only once it is saved: until
 *  then agents still go by the old choice. Other windows' choices are read again first. */
function saveAgentsOff(id, off) {
  const save = async () => {
    const list = agentsOffList((await call("prefs.get", { id: AGENTS_OFF })).value);
    if (off) list.add(id);
    else list.delete(id);
    const value = [...list].join(",");
    await call("prefs.set", { id: AGENTS_OFF, value });
    setAgentsOff(value);
  };
  agentsSaving = agentsSaving.then(save).catch((err) => {
    note("The agent switch couldn't be saved: " + err.message);
  });
  return agentsSaving;
}

/** A page opened from a tab agents are kept out of is kept from them too. */
function agentsFollow(opener, id) {
  if (opener && id && agentsOff.has(myTab + "::" + opener)) saveAgentsOff(myTab + "::" + id, true);
}

/** A closed page tab needs no switch any more; a window with no page left neither. */
function agentsForget(id, last) {
  if (agentsOff.has(myTab + "::" + id)) saveAgentsOff(myTab + "::" + id, false);
  if (last && windowOff()) saveAgentsOff(myTab, false);
}

agentsTabButton.addEventListener("click", () => {
  if (myTab && activeTab) saveAgentsOff(myTab + "::" + activeTab, !agentsOff.has(myTab + "::" + activeTab));
});
agentsWindowButton.addEventListener("click", () => {
  if (myTab) saveAgentsOff(myTab, !windowOff());
});
