"use strict";

/* ── The robot in the toolbar: lets agents into the page tab on screen, or keeps them out ── */

(() => {
  const style = document.createElement("style");
  style.textContent = `
#toolbar #agents { color: var(--green, var(--secure)); }
#toolbar #agents.off { color: var(--fg-dim, var(--text-dim)); }
#agents .slash { display: none; }
#agents.off .slash { display: inline; }
.ptab.agents-on .ptab-title::before {
  content: ""; display: inline-block; width: 6px; height: 6px; margin-right: 6px; border-radius: 50%;
  background: var(--green, var(--secure)); vertical-align: middle;
}
`;
  document.head.appendChild(style);
})();

/** The setting backend/__init__.py reads: the page tabs (`<window>::<tab>`) agents may use, by
 *  comma. A tab that isn't in it is off; the backend adds the ones agents open. */
const AGENTS_ON = "agentsOn";
/** Another window or the backend may save at the same moment: looked at again after this long. */
const AGENTS_CHECK_MS = 300;
const agentsButton = document.getElementById("agents");
agentsButton.classList.add("off");
let agentsOn = new Set();
/** One change at a time: each starts from what the one before it saved. */
let agentsSaving = Promise.resolve();

function agentsOnList(value) {
  return new Set((typeof value === "string" ? value : "").split(",").filter(Boolean));
}

function setAgentsOn(value) {
  agentsOn = agentsOnList(value);
  paintAgents();
}

/** index.html's names for the two. */
const AGENTS_OFF = AGENTS_ON;
const setAgentsOff = setAgentsOn;

function tabOn(id) {
  return !!myTab && agentsOn.has(myTab + "::" + id);
}

function paintAgents() {
  const state = (tabById(activeTab) || {}).state;
  const never = !!(state && state.person_only);
  const on = !never && !!activeTab && tabOn(activeTab);
  agentsButton.disabled = !myTab || !activeTab || never;
  agentsButton.classList.toggle("off", !on);
  agentsButton.setAttribute("aria-pressed", String(on));
  agentsButton.title = never ? "Agents never use account and payment pages."
    : on ? "Agents can use this tab. Press to keep them out."
    : "Agents can't see this tab. Press to let them in.";
  for (const el of strip.children) el.classList.toggle("agents-on", tabOn(el.dataset.tab));
}

/** Let agents into these page tabs, or keep them out. Shown only once it is saved: until then
 *  agents still go by the old choice. What others saved is read again first and kept. */
function saveAgentsOn(ids, on) {
  const save = async () => {
    for (let turn = 0; turn < 3; turn++) {
      if (turn) await new Promise((done) => setTimeout(done, AGENTS_CHECK_MS));
      const list = agentsOnList((await call("prefs.get", { id: AGENTS_ON })).value);
      if (ids.every((id) => list.has(id) === on)) {
        setAgentsOn([...list].join(","));
        return;
      }
      for (const id of ids) {
        if (on) list.add(id);
        else list.delete(id);
      }
      const value = [...list].join(",");
      await call("prefs.set", { id: AGENTS_ON, value });
      setAgentsOn(value);
    }
  };
  agentsSaving = agentsSaving.then(save).catch((err) => {
    note("The agent switch couldn't be saved: " + err.message);
  });
  return agentsSaving;
}

/** A page opened from a tab agents may use is theirs too. */
function agentsFollow(opener, id) {
  if (opener && id && tabOn(opener)) saveAgentsOn([myTab + "::" + id], true);
}

/** A closed page tab is on for nobody any more; with the last one, none of this window is. */
function agentsForget(id, last) {
  const mine = [...agentsOn].filter((x) => x === myTab + "::" + id || (last && x.startsWith(myTab + "::")));
  if (mine.length) saveAgentsOn(mine, false);
}

agentsButton.addEventListener("click", () => {
  if (myTab && activeTab) saveAgentsOn([myTab + "::" + activeTab], !tabOn(activeTab));
});
