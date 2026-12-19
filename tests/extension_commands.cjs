// Exercise real worker routing, credentials, frame ownership and navigation races.
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
let receive, heartbeat, startup, afterCommand = null, validPage = true, desktopReady = true, activeTab = 7;
let pairing, offline = false, retry;
const playerMessages = [], requests = [];
const sourceURL = "https://ani.nz/anime/example/episode-1";
const state = {session: "session-one", url: sourceURL, document: "top-one", media: "anilist:ANIME:20"};
const context = vm.createContext({
  console, Date, Map, Set, Promise, AbortSignal, TextEncoder,
  crypto: require("node:crypto").webcrypto,
  setTimeout: fn => { retry = fn; return 1; },
  clearTimeout: () => { retry = null; },
  chrome: {
    runtime: {id: "test-extension", onMessage: {addListener: fn => receive = fn},
      onStartup: {addListener: fn => startup = fn},
      getURL: name => `chrome-extension://test-extension/${name}`,
      getManifest: () => ({version: "2.0.0"})},
    storage: {local: {get: async () => ({bridgePort: 8793, bridgeToken: "private-token"})}},
    alarms: {create() {}, onAlarm: {addListener: fn => heartbeat = fn}},
    tabs: {query: async () => [{id: activeTab, windowId: 1}],
      onRemoved: {addListener() {}}, sendMessage: async (tab, message, target) => {
      if (["validate-overlay", "validate-document"].includes(message.type)) return {valid: validPage};
      if (message.type === "player-command") playerMessages.push({tab, message, target});
      return {status: "done"};
    }},
  },
  fetch: async (url, options) => {
    if (url.endsWith("/settings.json")) return {ok: !!pairing, json: async () => pairing};
    assert.equal(options.headers["X-AniPresence-Token"], "private-token");
    if (url.endsWith("/ping")) {
      requests.push({url, body: options.body});
      if (offline) throw new Error("Desktop restarting");
      return {ok: true, json: async () => ({ok: true})};
    }
    requests.push({url, body: JSON.parse(options.body)});
    if (url.endsWith("/report")) return {ok: true, json: async () => ({overlays: {"7": state}})};
    if (afterCommand) afterCommand();
    const body = JSON.parse(options.body);
    if (body.command === "desktopConfirm") return {ok: true, json: async () => ({status: desktopReady ? "ready" : "error"})};
    if (body.command === "desktopResult") return {ok: true, json: async () => ({status: "done"})};
    return {ok: true, json: async () => ({status: "done", playerAction: "togglePause"})};
  },
});
vm.runInContext(fs.readFileSync(path.join(__dirname, "../browser-extension/background.js"), "utf8"), context);
const top = {tab: {id: 7}, frameId: 0};
const frame = {tab: {id: 7}, frameId: 3};
function report(documentID = "top-one") {
  receive({type: "report", url: sourceURL, documentID, video: {hasVideo: false},
    reading: {fraction: 0.9, interactionAge: 1}, undeclared: "discard"}, top);
  receive({type: "report", url: "https://player.example/watch", documentID: "player-one",
    video: {hasVideo: true}}, frame);
}
function command(sender = top, overrides = {}) {
  return new Promise(resolve => {
    const accepted = receive({type: "overlay-command", command: "togglePause", session: state.session,
      document: "top-one", ...overrides}, sender, resolve);
    if (!accepted) resolve({status: "rejected"});
  });
}
(async () => {
  for (const [ua, name] of [["Chrome/143 Edg/143", "Edge"], ["Firefox/162", "Firefox"],
    ["Chrome/143 OPR/120", "Opera"], ["Chrome/143", "Chrome"], ["other", ""]])
    assert.equal(context.browserFamily({userAgent: ua}), name);
  assert.equal(context.browserFamily({brave: {}, userAgent: "Chrome/143"}), "Brave");
  offline = true;
  await startup();
  assert.equal(vm.runInContext("bridgeStatus", context), "reconnecting");
  offline = false;
  retry();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(vm.runInContext("bridgeStatus", context), "connected");
  assert.equal(vm.runInContext("retryTimer", context), null);
  requests.length = 0;
  await startup();
  assert.deepEqual(requests.pop(), {url: "http://127.0.0.1:8793/ping", body: undefined});
  pairing = {bridgePort: 51814, bridgeToken: "private-token"};
  await heartbeat({name: "anipresence-heartbeat"});
  assert.deepEqual(requests.pop(), {url: "http://127.0.0.1:51814/ping", body: undefined});
  assert.equal(vm.runInContext("bridgeStatus", context), "connected");
  pairing = null;
  report();
  await vm.runInContext("flush()", context);
  const forwarded = requests.find(row => row.url.endsWith("/report")).body.tabs[0];
  assert.equal(forwarded.reading, undefined);
  assert.equal(forwarded.undeclared, undefined);
  assert.equal((await command(frame)).status, "rejected");
  assert.equal((await command(top, {document: "stale"})).status, "error");
  assert.equal((await command()).status, "done");
  assert.equal(playerMessages.length, 1);
  assert.equal(playerMessages[0].target.frameId, 3);
  assert.equal(playerMessages[0].message.document, "player-one");
  assert.ok(!JSON.stringify(playerMessages).includes("private-token"));
  validPage = false;
  assert.equal((await command()).status, "error");
  assert.equal(playerMessages.length, 1);
  validPage = true;
  report("new-document");
  assert.equal((await command()).status, "error");
  await vm.runInContext("flush()", context);
  // A response for the old document cannot be installed in the replacement page.
  assert.equal(vm.runInContext("overlayStates.size", context), 0);
  report();
  await vm.runInContext("flush()", context);
  const panel = {id: "test-extension", url: "chrome-extension://test-extension/panel.html"};
  const panelMessage = (message, sender = panel) => new Promise(resolve => {
    if (!receive(message, sender, resolve)) resolve({status: "rejected"});
  });
  assert.equal((await panelMessage({type: "panel-state"}, top)).status, "rejected");
  assert.equal((await panelMessage({type: "panel-state"}, {...panel, id: "foreign"})).status, "rejected");
  const snapshot = await panelMessage({type: "panel-state"});
  assert.equal(snapshot.state.tab, "7");
  assert.ok(!JSON.stringify(snapshot).includes("private-token"));
  const panelCommand = {type: "panel-command", tab: "7", session: state.session,
    document: "top-one", command: "togglePause"};
  activeTab = 8;
  assert.equal((await panelMessage(panelCommand)).status, "error");
  activeTab = 7;
  assert.equal((await panelMessage({...panelCommand, command: "autoSkip"})).status, "error");
  assert.equal((await panelMessage({...panelCommand, document: "old"})).status, "error");
  assert.equal((await panelMessage(panelCommand)).status, "done");
  assert.equal(playerMessages.length, 2);
  const action = {id: "desktop-one", tab: "7", url: sourceURL, document: "top-one",
    playerDocument: "player-one", playerURL: "https://player.example/watch", command: "seekTo", position: 25, duration: 1200};
  const runDesktop = () => vm.runInContext(`runDesktopAction(${JSON.stringify(action)}, {bridgePort:8793,bridgeToken:"private-token"})`, context);
  await runDesktop();
  assert.equal(playerMessages.length, 3);
  assert.equal(playerMessages[2].message.command, "seekTo");
  assert.equal(playerMessages[2].target.frameId, 3);
  desktopReady = false;
  await runDesktop();
  assert.equal(playerMessages.length, 3);
  desktopReady = true;
  afterCommand = () => report("replaced-document");
  await runDesktop();
  assert.equal(playerMessages.length, 3);
  console.log("Extension command routing and stale-document checks passed.");
})().catch(error => { console.error(error); process.exitCode = 1; });
