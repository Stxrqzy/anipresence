/* Extension-owned popup/sidebar. Credentials stay in the background worker. */
const api = globalThis.browser || chrome;
const popup = api.extension.getViews({type: "popup"}).includes(window);
document.body.classList.toggle("popup", popup);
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
function displayConnection(status, family) {
  const labels = {connected: "Desktop connected", reconnecting: "Reconnecting…",
    unauthorized: "Pairing rejected", unpaired: "Pairing required", disconnected: "Desktop offline"};
  const hints = {
    connected: "Play an episode in this tab. If the player is already running, refresh the page and check Bridge site access.",
    reconnecting: "AniPresence is trying again. Keep the desktop app open.",
    unauthorized: "In AniPresence, click the browser indicator and choose Repair connection.",
    unpaired: "Start AniPresence to pair the installed Bridge, or open Connection settings to pair manually.",
    disconnected: "Open the AniPresence desktop app, then use the reconnect button above.",
  };
  field("connection").dataset.state = status;
  field("connection").textContent = labels[status] || labels.disconnected;
  field("browser").textContent = family ? `${family} Bridge` : "Browser Bridge";
  field("source").textContent = state ? (state.paused ? "PAUSED" : "NOW PLAYING") : "ACTIVE TAB";
  field("title").textContent = state?.title || (status === "connected" ? "Waiting for video" : "Connect to AniPresence");
  field("episode").textContent = state ? `Episode ${state.unit || "unknown"}` : hints[status] || hints.disconnected;
  field("playback").hidden = !state?.duration;
  document.querySelector(".controls").hidden = !state;
}
async function refresh(retry = false) {
  if (refreshing || busy || document.hidden) return;
  refreshing = true;
  try {
    const result = await api.runtime.sendMessage({type: retry ? "panel-retry" : "panel-state"});
    if (state?.document !== result?.state?.document) field("notice").textContent = "";
    state = result?.state || null; windowId = result?.windowId ?? null;
    displayConnection(result?.status, result?.browser);
    field("progress").value = state?.duration > 0 ? Math.min(1, Math.max(0, state.position / state.duration)) : 0;
    field("time").textContent = state ? `${clock(state.position)} / ${clock(state.duration)}` : "—";
    document.querySelector('[data-command="togglePause"]').textContent = state?.paused ? "Play" : "Pause";
    document.querySelector('[data-command="skip"]').textContent = state?.skip ? `Skip ${state.skip}` : "Skip segment";
  } catch (_) {
    state = null;
    displayConnection("disconnected");
  } finally {
    refreshing = false; controls();
  }
}
field("retry").addEventListener("click", async () => {
  if (refreshing || busy) return;
  field("retry").disabled = true;
  field("connection").textContent = "Checking desktop…";
  try { await refresh(true); } finally { field("retry").disabled = false; }
});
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
if (popup && (api.sidePanel || api.sidebarAction)) {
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
