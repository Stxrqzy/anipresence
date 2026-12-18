// Real picker and worker code with deterministic browser doubles.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const source = name => fs.readFileSync(path.join(__dirname, "../browser-extension", name), "utf8");
const url = "https://anime.example.com/watch/one";
const action = {id: "a".repeat(32), identity: "developer-example", plan: "b".repeat(64),
  scope: "c".repeat(32), document: "top-one", url, tab: "7", ttl: 60000};

function pickerChecks() {
  const listeners = new Map(), timers = new Map(), messages = [], hosts = [];
  let next = 0, href = url;
  const node = () => ({style: {}, append() {}, attachShadow: () => ({append() {}}),
    remove() { this.removed = true; }});
  const heading = {tagName: "H1", classList: [], parentElement: null, children: [{nodeType: 3, textContent: "Public Anime"}],
    getAttribute: name => name === "aria-label" ? "Episode 12.50" : null,
    getBoundingClientRect: () => ({left: 10, top: 20, width: 50, height: 30})};
  class Video {
    tagName = "VIDEO";
    classList = ["main"];
    addEventListener() {}
  }
  const video = new Video();
  const window = {}; window.top = window;
  const context = vm.createContext({
    console, Promise, Date, window, HTMLVideoElement: Video, location: {get href() { return href; }},
    NodeFilter: {SHOW_ELEMENT: 1, SHOW_TEXT: 4, FILTER_REJECT: 2, FILTER_ACCEPT: 1, FILTER_SKIP: 3},
    setTimeout: fn => { const id = ++next; timers.set(id, fn); return id; },
    clearTimeout: id => timers.delete(id),
    chrome: {runtime: {sendMessage: async message => { messages.push(message); }}},
    document: {
      createElement: node, documentElement: {append: host => hosts.push(host)},
      addEventListener: (name, fn) => listeners.set(name, fn),
      removeEventListener: (name, fn) => { if (listeners.get(name) === fn) listeners.delete(name); },
      elementsFromPoint: () => [heading, video],
      querySelectorAll: selector => selector === "h1" ? [heading] : selector === "video.main" ? [video] : [],
      createTreeWalker: (element, mask, filter) => {
        const nodes = [...element.children];
        return {nextNode() { while (nodes.length) { const n = nodes.shift(); if (filter.acceptNode(n) === 1) return n; } return null; }};
      },
    },
  });
  vm.runInContext(source("sdk.js"), context);
  vm.runInContext(source("picker.js"), context);
  const update = value => { context.action = value; vm.runInContext('AniPresencePicker.update(action, "top-one")', context); };
  const click = (trusted, target = heading) => listeners.get("click")?.({
    isTrusted: trusted, target, preventDefault() {}, stopImmediatePropagation() {},
  });
  update({...action, document: "stale"});
  assert.equal(listeners.size, 0);
  update(action);
  click(false);
  assert.equal(messages.length, 0);
  click(true, {...heading, tagName: "INPUT"});
  assert.equal(messages.length, 0);
  click(true, {...heading, parentElement: {tagName: "FORM"}});
  assert.equal(messages.length, 0);
  click(true);
  assert.equal(messages.length, 1);
  assert.equal(messages[0].selector, "h1");
  assert.equal(messages[0].text, "Public Anime");
  assert.equal(listeners.size, 0);
  assert.ok(hosts[0].removed);
  update(action); // Repeated delivery cannot restart a completed authorization.
  assert.equal(listeners.size, 0);
  update({...action, id: "d".repeat(32)});
  href += "/next";
  click(true);
  assert.equal(messages.length, 1);
  assert.equal(listeners.size, 0);
  href = url;
  update({...action, id: "e".repeat(32)});
  [...timers.values()][0]();
  assert.equal(listeners.size, 0);
  update({...action, id: "f".repeat(32)});
  update(null);
  assert.equal(listeners.size, 0);
  update({...action, id: "1".repeat(32), field: "episode", attribute: "aria-label"});
  click(true);
  assert.equal(messages.at(-1).text, "Episode 12.50");
  assert.equal(messages.at(-1).attribute, "aria-label");
  update({...action, id: "2".repeat(32), field: "episode", attribute: "value"});
  click(true);
  assert.equal(messages.length, 2);
  update({...action, id: "3".repeat(32), field: "players"});
  click(false, video);
  assert.equal(messages.length, 2);
  click(true); // The video sits under the element receiving the click.
  assert.equal(messages.at(-1).selector, "video.main");
  assert.equal(messages.at(-1).text, "");
  assert.equal(messages.at(-1).player_id, context.AniPresenceSDK.playerState(video).id);
  assert.equal(listeners.size, 0);
}

async function workerChecks() {
  let receive, responseActions = [action], afterConfig = null, now = 100000;
  const messages = [], posts = [];
  const context = vm.createContext({
    console, Map, Set, Promise, AbortSignal, TextEncoder, Date: {now: () => now},
    setTimeout: () => 1,
    chrome: {
      runtime: {onMessage: {addListener: fn => receive = fn}, getURL: () => "settings.json",
        getManifest: () => JSON.parse(source("manifest.json"))},
      storage: {local: {get: async () => {
        if (afterConfig) { const callback = afterConfig; afterConfig = null; callback(); }
        return {bridgePort: 8793, bridgeToken: "private-token"};
      }}},
      alarms: {create() {}, onAlarm: {addListener() {}}},
      tabs: {onRemoved: {addListener() {}}, sendMessage: async (tab, message, target) => {
        messages.push({tab, message, target}); return {};
      }},
    },
    fetch: async (endpoint, options) => {
      if (endpoint === "settings.json") return {ok: false};
      assert.equal(options.headers["X-AniPresence-Token"], "private-token");
      if (endpoint.endsWith("/report")) return {ok: true, json: async () => ({developerActions: responseActions})};
      assert.ok(endpoint.endsWith("/developer"));
      posts.push(JSON.parse(options.body));
      return {ok: true, json: async () => ({status: "accepted"})};
    },
  });
  vm.runInContext(source("background.js"), context);
  const top = {tab: {id: 7}, frameId: 0};
  const report = (documentID = "top-one") => receive({type: "report", url, documentID, video: {hasVideo: false}}, top);
  const flush = () => vm.runInContext("flush()", context);
  const result = (sender = top, extra = {}) => new Promise(resolve => {
    const accepted = receive({type: "developer-result", id: action.id, url, document: "top-one",
      status: "picked", selector: "h1", text: "Public Anime", matches: 1, ...extra}, sender, resolve);
    if (!accepted) resolve({status: "rejected"});
  });
  report(); await flush();
  assert.equal(messages.filter(row => row.message.type === "developer-picker")[0].target.frameId, 0);
  assert.ok(!JSON.stringify(messages).includes("private-token"));
  assert.equal((await result({tab: {id: 7}, frameId: 2})).status, "rejected");
  assert.equal((await result(top, {document: "stale"})).status, "error");
  assert.equal((await result(top, {tab: "forged"})).status, "accepted");
  assert.equal(posts[0].tab, "7");
  assert.equal((await result()).status, "error");
  await flush();
  afterConfig = () => report("new-document");
  assert.equal((await result()).status, "error");
  assert.equal(posts.length, 1);
  responseActions = [{...action, field: "players"}];
  report(); await flush();
  assert.equal((await result(top, {player_id: "main"})).status, "error");
  assert.equal((await result(top, {selector: "video.main", text: "", player_id: "main", position: 123})).status, "accepted");
  assert.equal(posts.at(-1).player_id, "main");
  assert.equal(posts.at(-1).position, undefined);
  responseActions = [{...action, field: "episode", attribute: "aria-label"}];
  report(); await flush();
  assert.equal((await result(top, {attribute: "value"})).status, "error");
  assert.equal((await result(top, {attribute: "aria-label"})).status, "accepted");
  assert.equal(posts.at(-1).attribute, "aria-label");
  responseActions = [action];
  report(); await flush(); now += 11000;
  assert.equal((await result()).status, "error");
  responseActions = []; await flush();
  assert.equal(messages.at(-2)?.message.type === "developer-picker" ? messages.at(-2).message.action :
    messages.filter(row => row.message.type === "developer-picker").at(-1).message.action, null);
}

pickerChecks();
workerChecks().then(() => console.log("Developer picker gesture, expiry, document, token and frame checks passed."))
  .catch(error => { console.error(error); process.exitCode = 1; });
