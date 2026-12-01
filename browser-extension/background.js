// AniPresence Bridge — background service worker.
//
// Coalesces the per-frame messages into the latest state per tab, then POSTs
// them to the desktop app's localhost bridge (127.0.0.1:<port>/report). The
// send is debounced so several tabs updating on the same poll tick cost one
// HTTP request; a failed send is simply retried on the next message, which
// keeps the app-disconnected case cheap.
//
// Frame merging: content.js runs in EVERY frame of a tab (all_frames). The
// top frame holds the anime page (URL + title the detector needs) but usually
// no <video>, while the player lives in a cross-origin <iframe> that DOES have
// the <video>. Left unmerged, the two reports stomp on each other and the app
// flips between "video present" and "nothing"; worse, the iframe's player URL
// never matches a site detector. So per tab we keep the top frame's page info
// and graft on the latest video state from whichever frame has one.

const DEFAULTS = { bridgePort: 8793, bridgeToken: "" };

let lastPerTab = new Map(); // tabKey -> { at, payload }
let sendTimer = null;
const TAB_TTL_MS = 45000;
const overlayStates = new Map();
let flushing = false;

chrome.runtime.onMessage.addListener((msg, sender, respond) => {
  if (!msg) return false;
  if (!sender.tab || !Number.isInteger(sender.tab.id) || !Number.isInteger(sender.frameId)) return false;
  if (msg.type === "overlay-command") {
    if (sender.frameId !== 0) return false;
    runOverlayCommand(msg, sender).then(respond, error => respond({status: "error", error: String(error.message || error)}));
    return true;
  }
  if (msg.type !== "report") return false;
  const tabKey = String(sender.tab.id);
  const hasVideo = !!(msg.video && msg.video.hasVideo);
  const isTop = sender.frameId === 0;

  let merged;
  let existing = lastPerTab.get(tabKey);
  if (isTop && existing && (msg.url !== existing.payload.url ||
      msg.documentID !== existing.payload.documentID)) {
    existing = null;
    overlayStates.delete(tabKey);
  }
  if (!existing && !isTop) return false;
  const now = Date.now();
  const retainVideo = existing && now - existing.videoAt < 15000 &&
    !(existing.videoFrame === sender.frameId && !hasVideo);
  if (existing) {
    // Keep the top frame's page URL/title; adopt any frame's video state.
    // visibility/focused describe the page, so they come from the top frame.
    merged = {
      ...existing.payload,
      url: isTop ? msg.url : existing.payload.url,
      title: isTop ? msg.title : existing.payload.title,
      episode: isTop ? (msg.episode ?? null) : existing.payload.episode,
      episodeTitle: isTop ? (msg.episodeTitle || '') : existing.payload.episodeTitle,
      readerVersion: isTop ? (msg.readerVersion || '') : existing.payload.readerVersion,
      documentID: isTop ? msg.documentID : existing.payload.documentID,
      visibility: isTop ? msg.visibility : existing.payload.visibility,
      focused: isTop ? msg.focused : existing.payload.focused,
      reading: isTop ? msg.reading : existing.payload.reading,
      video: hasVideo ? msg.video : retainVideo ? existing.payload.video : {hasVideo: false},
    };
  } else {
    merged = { ...msg };
  }

  // The app keys its per-tab store by `tab`, so it must be on the forwarded
  // payload (the content script itself has no stable tab id).
  lastPerTab.set(tabKey, { at: now,
    videoAt: hasVideo ? now : existing?.videoAt || 0,
    videoFrame: hasVideo ? sender.frameId : existing?.videoFrame,
    videoDocument: hasVideo ? msg.documentID : existing?.videoDocument,
    videoURL: hasVideo ? msg.url : existing?.videoURL,
    payload: { ...merged, tab: tabKey, playerVersion: 1,
      playerDocument: hasVideo ? msg.documentID : retainVideo ? existing.videoDocument : "",
      playerURL: hasVideo ? msg.url : retainVideo ? existing.videoURL : "" } });
  if (lastPerTab.size > 256) lastPerTab.delete(lastPerTab.keys().next().value);

  scheduleSend();
  return false;
});

// A tab that closes must vanish immediately; otherwise the heartbeat below
// would keep resurrecting it (its last snapshot sits in lastPerTab).
chrome.tabs.onRemoved.addListener((tabId) => {
  lastPerTab.delete(String(tabId));
  overlayStates.delete(String(tabId));
});

// Heartbeat: Chrome throttles setInterval in hidden/background tabs to about
// once a minute, which would let their 45s TTL expire and make the app flap
// between "connected" and "nothing" when you focus another window. A 30s alarm
// re-sends the last known state, so a tab you're still playing stays live.
chrome.alarms.create("anipresence-heartbeat", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "anipresence-heartbeat") flush();
});

function scheduleSend() {
  if (sendTimer) return;
  sendTimer = setTimeout(() => {
    sendTimer = null;
    flush();
  }, 600);
}

// The app writes settings.json into the extension folder on every startup, so
// it is the authoritative source and must be re-read each send (the worker may
// have been suspended since the file changed). Only when it's missing do we
// fall back to what the user saved in the Options page.
async function loadSettings() {
  try {
    const res = await fetch(chrome.runtime.getURL("settings.json"), { cache: "no-store" });
    if (res.ok) {
      const s = await res.json();
      return {
        bridgePort: Number.isInteger(s.bridgePort) ? s.bridgePort : undefined,
        bridgeToken: typeof s.bridgeToken === "string" ? s.bridgeToken : undefined,
      };
    }
  } catch (_) {
    // not in the bundle / packed-read only: fall through to storage.
  }
  return {};
}

async function getConfig() {
  const stored = await chrome.storage.local.get(DEFAULTS);
  const fromFile = await loadSettings();
  // The app-written file always wins; user-saved values are a fallback for
  // folders the app doesn't provision (e.g. a relocated copy).
  return { ...DEFAULTS, ...stored, ...fromFile };
}

async function flush() {
  if (flushing) return;
  flushing = true;
  try {
  const config = await getConfig();

  const now = Date.now();
  const live = [];
  for (const [tabKey, entry] of lastPerTab) {
    if (now - entry.at > TAB_TTL_MS) {
      // Tab stopped reporting (closed / navigated away); drop it.
      lastPerTab.delete(tabKey);
      overlayStates.delete(tabKey);
    } else {
      live.push(now-entry.videoAt > 15000 ? {...entry.payload, video: {hasVideo: false}} : entry.payload);
    }
  }
  if (!live.length) return;

  const endpoint = `http://127.0.0.1:${config.bridgePort || 8793}/report`;
  const response = await fetch(endpoint, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-AniPresence-Token": config.bridgeToken || "",
    },
    body: JSON.stringify({ tabs: live, at: now, extensionVersion: chrome.runtime.getManifest().version }),
    keepalive: true,
    signal: AbortSignal.timeout(6000),
  });
  if (response.ok) {
    const result = await response.json();
    for (const [tabKey, entry] of lastPerTab) {
      const state = result.overlays?.[tabKey];
      const valid = state && state.url === entry.payload.url && state.document === entry.payload.documentID;
      if (valid) overlayStates.set(tabKey, state); else overlayStates.delete(tabKey);
      chrome.tabs.sendMessage(Number(tabKey), {type: "overlay-state",
        document: entry.payload.documentID, state: valid ? state : null}, {frameId: 0}).catch(() => {});
    }
    for (const action of (result.desktopActions || []).slice(0, 16)) {
      await runDesktopAction(action, config);
    }
  }
  } catch (_) {
    // Desktop app not running (or the port is closed). Nothing to do here;
    // the next content-script message will re-attempt.
  } finally {
    flushing = false;
  }
}

async function runDesktopAction(action, config) {
  const post = async body => {
    const response = await fetch(`http://127.0.0.1:${config.bridgePort || 8793}/command`, {
      method: "POST", headers: {"Content-Type": "application/json", "X-AniPresence-Token": config.bridgeToken || ""},
      body: JSON.stringify(body), signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) throw new Error("Desktop command rejected");
    return response.json();
  };
  try {
    if (!["togglePause", "seekTo"].includes(action.command) || typeof action.id !== "string") return;
    const target = lastPerTab.get(action.tab);
    if (!target || target.payload.url !== action.url || target.payload.documentID !== action.document ||
        target.videoDocument !== action.playerDocument || target.videoURL !== action.playerURL ||
        Date.now()-target.videoAt > 15000) return;
    const confirmation = await post({id: action.id, command: "desktopConfirm"});
    if (confirmation.status !== "ready") return;
    const valid = await chrome.tabs.sendMessage(Number(action.tab), {type: "validate-document",
      document: action.document, url: action.url}, {frameId: 0});
    const current = lastPerTab.get(action.tab);
    if (!valid?.valid || !current || current.payload.documentID !== action.document ||
        current.videoDocument !== action.playerDocument || current.videoURL !== action.playerURL) {
      throw new Error("Browser document changed");
    }
    const result = await chrome.tabs.sendMessage(Number(action.tab), {type: "player-command",
      document: action.playerDocument, url: action.playerURL, command: action.command,
      position: action.position, duration: action.duration}, {frameId: current.videoFrame});
    await post({id: action.id, command: "desktopResult", status: result?.status === "done" ? "done" : "error",
      error: result?.error || ""});
  } catch (error) {
    try { await post({id: action.id, command: "desktopResult", status: "error", error: String(error.message || error)}); }
    catch (_) { /* An unacknowledged action expires; it is never replayed. */ }
  }
}

async function runOverlayCommand(msg, sender) {
  const tab = String(sender.tab.id);
  const state = overlayStates.get(tab);
  const allowed = new Set(["togglePause", "bookmark", "openDetails", "hide", "theme", "position", "skip", "autoSkip"]);
  const current = lastPerTab.get(tab);
  if (!allowed.has(msg.command) || !state || msg.session !== state.session ||
      !current || current.payload.url !== state.url || current.payload.documentID !== msg.document) {
    throw new Error("Overlay session changed. Wait for it to reconnect.");
  }
  const config = await getConfig();
  const command = {id: crypto.randomUUID(), command: msg.command, tab, session: state.session, automatic: msg.automatic === true};
  const deadline = Date.now() + 16000;
  while (Date.now() < deadline) {
    if (overlayStates.get(tab)?.session !== state.session || lastPerTab.get(tab)?.payload.url !== state.url)
      throw new Error("Browser or account session changed.");
    const response = await fetch(`http://127.0.0.1:${config.bridgePort || 8793}/command`, {
      method: "POST", headers: {"Content-Type": "application/json", "X-AniPresence-Token": config.bridgeToken || ""},
      body: JSON.stringify(command), signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) throw new Error("Desktop command was rejected.");
    const result = await response.json();
    if (result.status === "error") throw new Error(result.error || "Command failed.");
    if (result.status === "done") {
      if (result.playerAction) {
        const confirmed = await chrome.tabs.sendMessage(sender.tab.id, {type: "validate-overlay",
          document: current.payload.documentID, session: state.session, url: state.url}, {frameId: 0});
        if (!confirmed?.valid) throw new Error("The page changed before the player action.");
        const target = lastPerTab.get(tab);
        if (!target?.videoDocument || Date.now() - target.videoAt > 15000) throw new Error("Player is no longer available.");
        return await chrome.tabs.sendMessage(sender.tab.id, {type: "player-command",
          document: target.videoDocument, url: target.videoURL, command: result.playerAction,
          interval: result.interval}, {frameId: target.videoFrame});
      }
      return result;
    }
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  throw new Error("Desktop command timed out.");
}
