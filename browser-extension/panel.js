/* Extension-owned popup/sidebar. Credentials stay in the background worker. */
const api = globalThis.browser || chrome;
const buttons = [...document.querySelectorAll("[data-command]")];
const field = id => document.getElementById(id);
let state = null, windowId = null, busy = false, refreshing = false, timer = null;
const clock = seconds => {
  if (!Number.isFinite(seconds) || seconds < 0) return "—";
  return `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
};
function controls() {
  for (const button of buttons) button.disabled = busy || !state ||
    (["togglePause", "skip"].includes(button.dataset.command) && !state.player) ||
    (button.dataset.command === "skip" && !state.skip);
}
async function refresh() {
  if (refreshing || busy || document.hidden) return;
  refreshing = true;
  try {
    const result = await api.runtime.sendMessage({type: "panel-state"});
    state = result?.state || null; windowId = result?.windowId ?? null;
    field("connection").textContent = result?.status === "connected" ? "Desktop connected" :
      result?.status === "unauthorized" ? "Pairing token does not match. Check connection settings." : "Desktop unavailable";
    field("title").textContent = state?.title || "Ready for your next episode";
    field("episode").textContent = state ? `Episode ${state.unit || "unknown"}` : "Open a supported anime tab. Desktop privacy may hide playback.";
    field("progress").value = state?.duration > 0 ? Math.min(1, Math.max(0, state.position / state.duration)) : 0;
    field("time").textContent = state ? `${clock(state.position)} / ${clock(state.duration)}` : "—";
    document.querySelector('[data-command="togglePause"]').textContent = state?.paused ? "Play" : "Pause";
    document.querySelector('[data-command="skip"]').textContent = state?.skip ? `Skip ${state.skip}` : "Skip segment";
  } catch (_) {
    state = null; field("connection").textContent = "Desktop unavailable";
  } finally {
    refreshing = false; controls();
  }
}
for (const button of buttons) button.addEventListener("click", async event => {
  if (!event.isTrusted || busy || !state) return;
  busy = true; controls(); field("notice").textContent = "Working…";
  try {
    const result = await api.runtime.sendMessage({type: "panel-command", command: button.dataset.command,
      tab: state.tab, session: state.session, document: state.document});
    field("notice").textContent = result?.status === "done" ? "Done" : result?.error || "Command unavailable";
  } catch (_) { field("notice").textContent = "Desktop unavailable"; }
  finally { busy = false; controls(); refresh(); }
});
field("settings").addEventListener("click", () => api.runtime.openOptionsPage());
if (api.sidePanel || api.sidebarAction) {
  field("sidebar").hidden = false;
  field("sidebar").addEventListener("click", async () => {
    try {
      if (api.sidebarAction) await api.sidebarAction.open();
      else if (Number.isInteger(windowId)) await api.sidePanel.open({windowId});
    } catch (_) { field("notice").textContent = "Use the browser's side-panel menu to open AniPresence."; }
  });
}
function visibility() {
  clearInterval(timer); timer = null;
  if (!document.hidden) { refresh(); timer = setInterval(refresh, 3000); }
}
document.addEventListener("visibilitychange", visibility);
window.addEventListener("pagehide", () => clearInterval(timer));
visibility();
