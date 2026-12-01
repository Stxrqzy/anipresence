// Exercise real worker routing, credentials, frame ownership and navigation races.
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
let receive, afterCommand = null, validPage = true, desktopReady = true;
const playerMessages = [], requests = [];
const sourceURL = "https://ani.nz/anime/example/episode-1";
const state = {session: "session-one", url: sourceURL, document: "top-one", media: "anilist:ANIME:20"};
const context = vm.createContext({
  console, Date, Map, Set, Promise, AbortSignal,
  crypto: require("node:crypto").webcrypto,
  setTimeout: () => 1,
  chrome: {
    runtime: {onMessage: {addListener: fn => receive = fn}, getURL: () => "settings.json",
      getManifest: () => ({version: "1.9.0"})},
    storage: {local: {get: async () => ({bridgePort: 8793, bridgeToken: "private-token"})}},
    alarms: {create() {}, onAlarm: {addListener() {}}},
    tabs: {onRemoved: {addListener() {}}, sendMessage: async (tab, message, target) => {
      if (["validate-overlay", "validate-document"].includes(message.type)) return {valid: validPage};
      if (message.type === "player-command") playerMessages.push({tab, message, target});
      return {status: "done"};
    }},
  },
  fetch: async (url, options) => {
    if (url === "settings.json") return {ok: false};
    assert.equal(options.headers["X-AniPresence-Token"], "private-token");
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
  receive({type: "report", url: sourceURL, documentID, video: {hasVideo: false}}, top);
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
  report();
  await vm.runInContext("flush()", context);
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
  const action = {id: "desktop-one", tab: "7", url: sourceURL, document: "top-one",
    playerDocument: "player-one", playerURL: "https://player.example/watch", command: "seekTo", position: 25, duration: 1200};
  const runDesktop = () => vm.runInContext(`runDesktopAction(${JSON.stringify(action)}, {bridgePort:8793,bridgeToken:"private-token"})`, context);
  await runDesktop();
  assert.equal(playerMessages.length, 2);
  assert.equal(playerMessages[1].message.command, "seekTo");
  assert.equal(playerMessages[1].target.frameId, 3);
  desktopReady = false;
  await runDesktop();
  assert.equal(playerMessages.length, 2);
  desktopReady = true;
  afterCommand = () => report("replaced-document");
  await runDesktop();
  assert.equal(playerMessages.length, 2);
  console.log("Extension command routing and stale-document checks passed.");
})().catch(error => { console.error(error); process.exitCode = 1; });
