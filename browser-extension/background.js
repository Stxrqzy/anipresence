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

// Derive the family here, never from a page. Only this short name goes to
// the desktop; two browser families can both have a tab with ID 1.
function browserFamily(nav) {
  if (!nav) return "";
  const brands = (nav.userAgentData?.brands || []).map(row => row.brand);
  const ua = nav.userAgent || "";
  if (nav.brave || brands.includes("Brave")) return "Brave";
  if (brands.includes("Microsoft Edge") || /\bEdg\//.test(ua)) return "Edge";
  if (brands.includes("Opera") || /\bOPR\//.test(ua)) return "Opera";
  if (/\bFirefox\//.test(ua)) return "Firefox";
  if (brands.includes("Google Chrome") || /\b(?:Headless)?Chrome\//.test(ua)) return "Chrome";
  return "";
}
const family = browserFamily(globalThis.navigator);
const tabKeyFor = id => family ? `${family}:${id}` : String(id);
const localId = key => Number(key.split(":").pop());
function bridgeHeaders(config) {
  return {"X-AniPresence-Token": config.bridgeToken, "X-AniPresence-Browser": family,
    "X-AniPresence-Version": chrome.runtime.getManifest().version};
}

let lastPerTab = new Map(); // tabKey -> { at, payload }
let sendTimer = null;
const TAB_TTL_MS = 45000;
const overlayStates = new Map();
const extensionFrames = new Map();
const developerActions = new Map();
let flushing = false;
let bridgeStatus = "disconnected";
let retryTimer = null, failures = 0;

function connectionResult(status) {
  if (retryTimer !== null) clearTimeout(retryTimer);
  retryTimer = null;
  if (status === "connected") {
    failures = 0;
    bridgeStatus = status;
    return;
  }
  overlayStates.clear();
  bridgeStatus = status;
  // Short desktop restarts recover quickly. The browser alarm takes over
  // after three attempts, including when the worker is suspended.
  if (status === "disconnected" && failures < 3) {
    bridgeStatus = "reconnecting";
    retryTimer = setTimeout(() => { retryTimer = null; flush(true); }, 1500 * 2 ** failures++);
  }
}

function isPanel(sender) {
  return !sender.tab && sender.id === chrome.runtime.id &&
    sender.url === chrome.runtime.getURL("panel.html");
}

async function panelRequest(msg) {
  const [tab] = await chrome.tabs.query({active: true, lastFocusedWindow: true});
  if (!tab || !Number.isInteger(tab.id)) return {status: bridgeStatus, state: null};
  if (msg.type === "panel-retry") {
    failures = 0;
    await flush(true);
  } else if (msg.type === "panel-state" && (!lastPerTab.size || bridgeStatus !== "connected")) {
    await flush(true);
  }
  const key = tabKeyFor(tab.id), current = lastPerTab.get(key), state = overlayStates.get(key);
  const valid = current && state && Date.now()-state.receivedAt < 20000 &&
    Date.now()-current.at < TAB_TTL_MS && current.payload.documentID === state.document &&
    current.payload.url === state.url;
  if (msg.type === "panel-command") {
    if (!valid || msg.tab !== key || msg.session !== state.session || msg.document !== state.document ||
        !["togglePause", "openDetails", "skip"].includes(msg.command))
      throw new Error("Active tab or playback session changed.");
    return runOverlayCommand(msg, {tab: {id: tab.id}, frameId: 0}, true);
  }
  return {status: bridgeStatus, browser: family, windowId: tab.windowId, state: valid ? {
    tab: key, session: state.session, document: state.document, title: state.title,
    unit: state.unit, position: state.position, duration: state.duration,
    paused: state.paused, skip: state.skip?.category || "", player: !!current.payload.video?.hasVideo,
  } : null};
}

function extensionSnapshot(frames, now) {
  const result = Object.create(null);
  if (!frames) return result;
  for (const [frame, value] of frames) if (now-value.at > 15000) frames.delete(frame);
  const topData = frames.get(0)?.data || {};
  for (const [identity, data] of Object.entries(topData).slice(0, 8)) {
    if (!data || typeof data !== "object") continue;
    const players = [];
    for (const value of frames.values()) {
      const current = value.data[identity];
      if (current?.plan === data.plan && current?.scope === data.scope && Array.isArray(current.players))
        players.push(...current.players.slice(0, 16));
    }
    result[identity] = {...data, players: players.slice(0, 16)};
  }
  return result;
}

chrome.runtime.onMessage.addListener((msg, sender, respond) => {
  if (!msg) return false;
  if (["panel-state", "panel-command", "panel-retry"].includes(msg.type)) {
    if (!isPanel(sender)) return false;
    panelRequest(msg).then(respond, error => respond({status: "error", error: String(error.message || error)}));
    return true;
  }
  if (!sender.tab || !Number.isInteger(sender.tab.id) || !Number.isInteger(sender.frameId)) return false;
  if (msg.type === "developer-result") {
    if (sender.frameId !== 0) return false;
    runDeveloperResult(msg, sender).then(respond, () => respond({status: "error", error: "Developer session expired"}));
    return true;
  }
  if (msg.type === "overlay-command") {
    if (sender.frameId !== 0) return false;
    runOverlayCommand(msg, sender).then(respond, error => respond({status: "error", error: String(error.message || error)}));
    return true;
  }
  if (msg.type !== "report") return false;
  const tabKey = tabKeyFor(sender.tab.id);
  const hasVideo = !!(msg.video && msg.video.hasVideo);
  const isTop = sender.frameId === 0;

  let merged;
  let existing = lastPerTab.get(tabKey);
  if (isTop && existing && (msg.url !== existing.payload.url ||
      msg.documentID !== existing.payload.documentID)) {
    existing = null;
    overlayStates.delete(tabKey);
    extensionFrames.delete(tabKey);
    developerActions.delete(tabKey);
  }
  if (!existing && !isTop) return false;
  if (!isTop && /^https:\/\/(?:[\w-]+\.)*netflix\.com\/(?:[^/]+\/)?watch\//i.test(existing.payload.url)) return false;
  const now = Date.now();
  let frames = extensionFrames.get(tabKey);
  if (!frames) { frames = new Map(); extensionFrames.set(tabKey, frames); }
  if (msg.extensionData && typeof msg.extensionData === "object" && !Array.isArray(msg.extensionData)) {
    frames.set(sender.frameId, {at: now, data: msg.extensionData, document: msg.documentID, url: msg.url});
  }
  while (frames.size > 16) frames.delete(frames.keys().next().value);
  const extensionData = extensionSnapshot(frames, now);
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
      netflix: isTop ? msg.netflix : existing.payload.netflix,
      readerVersion: isTop ? (msg.readerVersion || '') : existing.payload.readerVersion,
      documentID: isTop ? msg.documentID : existing.payload.documentID,
      visibility: isTop ? msg.visibility : existing.payload.visibility,
      focused: isTop ? msg.focused : existing.payload.focused,
      video: hasVideo ? msg.video : retainVideo ? existing.payload.video : {hasVideo: false},
    };
  } else {
    // Only the anime report protocol crosses into the desktop process. Old
    // content scripts can remain alive after an extension update.
    merged = Object.fromEntries(
      ["url", "title", "episode", "episodeTitle", "netflix", "readerVersion", "documentID",
       "visibility", "focused", "video"].filter(key => key in msg).map(key => [key, msg[key]])
    );
  }

  // The app keys its per-tab store by `tab`, so it must be on the forwarded
  // payload (the content script itself has no stable tab id).
  lastPerTab.set(tabKey, { at: now,
    videoAt: hasVideo ? now : existing?.videoAt || 0,
    videoFrame: hasVideo ? sender.frameId : existing?.videoFrame,
    videoDocument: hasVideo ? msg.documentID : existing?.videoDocument,
    videoURL: hasVideo ? msg.url : existing?.videoURL,
    payload: { ...merged, extensionData, tab: tabKey, playerVersion: 1,
      playerDocument: hasVideo ? msg.documentID : retainVideo ? existing.videoDocument : "",
      playerURL: hasVideo ? msg.url : retainVideo ? existing.videoURL : "" } });
  if (lastPerTab.size > 256) {
    const oldest = lastPerTab.keys().next().value;
    lastPerTab.delete(oldest); extensionFrames.delete(oldest); overlayStates.delete(oldest);
    developerActions.delete(oldest);
  }

  scheduleSend();
  return false;
});

// A tab that closes must vanish immediately; otherwise the heartbeat below
// would keep resurrecting it (its last snapshot sits in lastPerTab).
chrome.tabs.onRemoved.addListener((tabId) => {
  const key = tabKeyFor(tabId);
  lastPerTab.delete(key);
  overlayStates.delete(key);
  extensionFrames.delete(key);
  developerActions.delete(key);
});

// Heartbeat: Chrome throttles setInterval in hidden/background tabs to about
// once a minute, which would let their 45s TTL expire and make the app flap
// between "connected" and "nothing" when you focus another window. A 30s alarm
// re-sends the last known state, or pings without page data when there are
// no reportable tabs (for example, when Chrome opens on the New Tab page).
chrome.alarms.create("anipresence-heartbeat", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "anipresence-heartbeat") return flush(true);
});
chrome.runtime.onStartup?.addListener(() => flush(true));
chrome.runtime.onInstalled?.addListener(() => flush(true));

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

async function flush(checkIdle = false) {
  if (flushing) return;
  flushing = true;
  try {
  const config = await getConfig();
  if (!config.bridgeToken) return connectionResult("unpaired");

  const now = Date.now();
  const live = [];
  for (const [tabKey, entry] of lastPerTab) {
    if (now - entry.at > TAB_TTL_MS) {
      // Tab stopped reporting (closed / navigated away); drop it.
      lastPerTab.delete(tabKey);
      overlayStates.delete(tabKey);
      extensionFrames.delete(tabKey);
      developerActions.delete(tabKey);
    } else {
      live.push({...entry.payload, sampleAgeMs: Math.max(0,now-entry.videoAt),
        extensionData: extensionSnapshot(extensionFrames.get(tabKey), now),
        video: now-entry.videoAt > 15000 ? {hasVideo: false} : entry.payload.video});
    }
  }
   if (!live.length) {
     if (!checkIdle) return;
     const ping = await fetch(`http://127.0.0.1:${config.bridgePort || 8793}/ping`, {
       method: "POST", headers: bridgeHeaders(config), redirect: "error",
       signal: AbortSignal.timeout(3000),
     });
     const accepted = ping.ok && (await ping.json()).ok === true;
     connectionResult(accepted ? "connected" : ping.status === 403 ? "unauthorized" : "disconnected");
     overlayStates.clear();
     return;
   }
  live.sort((a, b) => Number(!!b.focused)-Number(!!a.focused) ||
    Number(b.visibility === "visible")-Number(a.visibility === "visible"));
  const bounded = [];
  let bytes = 0;
  for (const payload of live) {
    const size = new TextEncoder().encode(JSON.stringify(payload)).length;
    if (bytes+size > 850000) continue;
    bounded.push(payload); bytes += size;
  }
  if (!bounded.length) return;

  const endpoint = `http://127.0.0.1:${config.bridgePort || 8793}/report`;
  const response = await fetch(endpoint, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...bridgeHeaders(config),
    },
    body: JSON.stringify({ tabs: bounded, at: now, extensionVersion: chrome.runtime.getManifest().version }),
    signal: AbortSignal.timeout(6000), redirect: "error",
  });
  if (response.ok) {
    const result = await response.json();
    connectionResult("connected");
    const requested = new Map((Array.isArray(result.developerActions) ? result.developerActions : []).slice(0, 1)
      .filter(action => action && typeof action.tab === "string").map(action => [action.tab, action]));
    for (const [tabKey, entry] of lastPerTab) {
      chrome.tabs.sendMessage(localId(tabKey), {type: "extension-plans",
        plans: Array.isArray(result.extensionPlans) ? result.extensionPlans.slice(0, 64) : []}).catch(() => {});
      const request = requested.get(tabKey);
      const authorized = request && request.document === entry.payload.documentID && request.url === entry.payload.url;
      if (authorized || developerActions.has(tabKey)) {
        if (authorized) developerActions.set(tabKey, {...request, at: Date.now()});
        else developerActions.delete(tabKey);
        chrome.tabs.sendMessage(localId(tabKey), {type: "developer-picker", action: authorized ? request : null},
          {frameId: 0}).catch(() => {});
      }
      const state = result.overlays?.[tabKey];
      const valid = state && state.url === entry.payload.url && state.document === entry.payload.documentID;
      if (valid) overlayStates.set(tabKey, {...state, receivedAt: Date.now()}); else overlayStates.delete(tabKey);
      chrome.tabs.sendMessage(localId(tabKey), {type: "overlay-state",
        document: entry.payload.documentID, state: valid && state.overlayVisible !== false ? state : null}, {frameId: 0}).catch(() => {});
    }
    for (const action of (result.desktopActions || []).slice(0, 16)) {
      await runDesktopAction(action, config);
    }
  } else {
    connectionResult(response.status === 403 ? "unauthorized" : "disconnected");
  }
  } catch (_) {
    connectionResult("disconnected");
    // Desktop app not running (or the port is closed). Nothing to do here;
    // the next content-script message will re-attempt.
    for (const tab of developerActions.keys())
      chrome.tabs.sendMessage(localId(tab), {type: "developer-picker", action: null}, {frameId: 0}).catch(() => {});
    developerActions.clear();
  } finally {
    flushing = false;
  }
}

async function runDeveloperResult(msg, sender) {
  const tab = tabKeyFor(sender.tab.id), action = developerActions.get(tab), current = lastPerTab.get(tab);
  if (!action || !current || Date.now()-action.at > 10000 || msg.id !== action.id ||
      msg.document !== action.document || msg.url !== action.url ||
      current.payload.documentID !== action.document || current.payload.url !== action.url ||
      !["picked", "cancelled"].includes(msg.status)) throw new Error("Developer session expired");
  const config = await getConfig();
  if (developerActions.get(tab) !== action || lastPerTab.get(tab)?.payload.documentID !== action.document ||
      lastPerTab.get(tab)?.payload.url !== action.url) throw new Error("Developer document changed");
  // Use the browser-owned tab identity, never a tab supplied by the content script.
  const body = {id: action.id, tab, document: action.document, url: action.url, status: msg.status};
  if (msg.status === "picked") {
    if (typeof msg.selector !== "string" || msg.selector.length > 200 ||
        typeof msg.text !== "string" || msg.text.length > 4096 || !Number.isInteger(msg.matches) ||
        msg.matches < 1 || msg.matches > 8) throw new Error("Invalid element selection");
    Object.assign(body, {selector: msg.selector, text: msg.text, matches: msg.matches});
    if (action.field === "players") {
      if (typeof msg.player_id !== "string" || !msg.player_id || msg.player_id.length > 100 || msg.text)
        throw new Error("Invalid video selection");
      body.player_id = msg.player_id;
    } else if (action.attribute && action.attribute !== "text") {
      if (msg.attribute !== action.attribute) throw new Error("Wrong metadata attribute");
      body.attribute = msg.attribute;
    }
  }
  developerActions.delete(tab);
  const response = await fetch(`http://127.0.0.1:${config.bridgePort || 8793}/developer`, {
    method: "POST", headers: {"Content-Type": "application/json", "X-AniPresence-Token": config.bridgeToken || ""},
    body: JSON.stringify(body), signal: AbortSignal.timeout(5000), redirect: "error",
  });
  if (!response.ok) throw new Error("Developer result rejected");
  return response.json();
}

// Only route to an element observed in this tab's latest frame snapshots.
function playerRoute(tab, entry, id) {
  if (!id || id === entry.payload.video?.playerID) {
    return {frameId: entry.videoFrame, document: entry.videoDocument, url: entry.videoURL};
  }
  for (const [frameId, frame] of extensionFrames.get(tab) || []) {
    if (Date.now()-frame.at > 15000) continue;
    if (Object.values(frame.data).some(plan => plan.players?.some(player => player.id === id)))
      return {frameId, document: frame.document, url: frame.url};
  }
  throw new Error("Selected player changed");
}

async function runDesktopAction(action, config) {
  const post = async body => {
    const response = await fetch(`http://127.0.0.1:${config.bridgePort || 8793}/command`, {
      method: "POST", headers: {"Content-Type": "application/json", "X-AniPresence-Token": config.bridgeToken || ""},
      body: JSON.stringify(body), signal: AbortSignal.timeout(5000), redirect: "error",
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
    const valid = await chrome.tabs.sendMessage(localId(action.tab), {type: "validate-document",
      document: action.document, url: action.url}, {frameId: 0});
    const current = lastPerTab.get(action.tab);
    if (!valid?.valid || !current || current.payload.documentID !== action.document ||
        current.videoDocument !== action.playerDocument || current.videoURL !== action.playerURL) {
      throw new Error("Browser document changed");
    }
    const route = playerRoute(action.tab, current, action.playerID);
    const result = await chrome.tabs.sendMessage(localId(action.tab), {type: "player-command",
      document: route.document, url: route.url, playerID: action.playerID, command: action.command,
      position: action.position, duration: action.duration}, {frameId: route.frameId});
    await post({id: action.id, command: "desktopResult", status: result?.status === "done" ? "done" : "error",
      error: result?.error || ""});
  } catch (error) {
    try { await post({id: action.id, command: "desktopResult", status: "error", error: String(error.message || error)}); }
    catch (_) { /* An unacknowledged action expires; it is never replayed. */ }
  }
}

async function runOverlayCommand(msg, sender, panel = false) {
  const tab = tabKeyFor(sender.tab.id);
  const state = overlayStates.get(tab);
  const allowed = new Set(["togglePause", "openDetails", "hide", "theme", "position", "skip", "autoSkip"]);
  const current = lastPerTab.get(tab);
  if (!allowed.has(msg.command) || !state || (!panel && state.overlayVisible === false) || msg.session !== state.session ||
      Date.now()-state.receivedAt >= 20000 ||
      !current || current.payload.url !== state.url || current.payload.documentID !== msg.document) {
    throw new Error("Overlay session changed. Wait for it to reconnect.");
  }
  const config = await getConfig();
  const command = {id: crypto.randomUUID(), command: msg.command, tab, session: state.session, automatic: msg.automatic === true};
  const deadline = Date.now() + 16000;
  while (Date.now() < deadline) {
    if (overlayStates.get(tab)?.session !== state.session || lastPerTab.get(tab)?.payload.url !== state.url ||
        lastPerTab.get(tab)?.payload.documentID !== state.document)
      throw new Error("Browser or account session changed.");
    const response = await fetch(`http://127.0.0.1:${config.bridgePort || 8793}/command`, {
      method: "POST", headers: {"Content-Type": "application/json", "X-AniPresence-Token": config.bridgeToken || ""},
      body: JSON.stringify(command), signal: AbortSignal.timeout(5000), redirect: "error",
    });
    if (!response.ok) throw new Error("Desktop command was rejected.");
    const result = await response.json();
    if (result.status === "error") throw new Error(result.error || "Command failed.");
    if (result.status === "done") {
      if (result.playerAction) {
        const confirmed = await chrome.tabs.sendMessage(sender.tab.id, {type: panel ? "validate-document" : "validate-overlay",
          document: current.payload.documentID, session: state.session, url: state.url}, {frameId: 0});
        if (!confirmed?.valid) throw new Error("The page changed before the player action.");
        const target = lastPerTab.get(tab);
        if (!target?.videoDocument || target.payload.documentID !== state.document || target.payload.url !== state.url ||
            target.videoDocument !== current.videoDocument || target.videoURL !== current.videoURL ||
            overlayStates.get(tab)?.session !== state.session || Date.now() - target.videoAt > 15000)
          throw new Error("Player is no longer available.");
        const route = playerRoute(tab, target, state.playerID);
        return await chrome.tabs.sendMessage(sender.tab.id, {type: "player-command",
          document: route.document, url: route.url, playerID: state.playerID, command: result.playerAction,
          interval: result.interval}, {frameId: route.frameId});
      }
      return result;
    }
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  throw new Error("Desktop command timed out.");
}
