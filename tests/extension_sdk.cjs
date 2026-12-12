// Real SDK collector with deterministic DOM doubles; no live-site certification.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
class Video {
  addEventListener(event, callback) { this["on"+event] = callback; }
  constructor(id, duration, paused) {
    Object.assign(this, {id, tagName: "VIDEO", currentTime: 45, duration, paused, ended: false,
      seeking: false, playbackRate: 1.5});
  }
}
const heading = {tagName: "H1", children: [{nodeType: 3, textContent: "Public Anime"}], getAttribute: () => null};
const episode = {tagName: "BUTTON", children: [], getAttribute: name => name === "data-episode-number" ? "12.50" : null};
const privateHeading = {...heading, parentElement: {tagName: "FORM"}, children: [{nodeType: 3, textContent: "form-secret"}]};
const videos = [new Video("trailer", 30, true), new Video("main", 1440, false)];
let hostname = "anime.example.com";
const context = vm.createContext({
  console, TextEncoder, HTMLVideoElement: Video,
  performance: {now: () => 1},
  location: {get hostname() { return hostname; }, get href() { return "https://"+hostname+"/watch/one"; }},
  NodeFilter: {SHOW_ELEMENT: 1, SHOW_TEXT: 4, FILTER_REJECT: 2, FILTER_ACCEPT: 1, FILTER_SKIP: 3},
  document: {
    querySelector: selector => selector === 'script[type="application/ld+json"]' ? {
      textContent: '{"partOfSeries":{"name":"Structured Anime"},"episodeNumber":"12.50","private_token":"do-not-copy"}'
    } : null,
     querySelectorAll: selector => selector === "h1" ? [privateHeading, heading] : selector === "[data-episode-number]" ? [episode] :
      selector === "video" ? videos : [],
    createTreeWalker: (element, mask, filter) => {
      const nodes = [...element.children];
      return {nextNode() { while (nodes.length) { const node = nodes.shift(); if (filter.acceptNode(node) === 1) return node; } return null; }};
    }
  }
});
vm.runInContext(fs.readFileSync(path.join(__dirname, "../browser-extension/sdk.js"), "utf8"), context);
const plan = {id: "example-anime", version: "1.0.0", plan: "a".repeat(64),
  domains: ["anime.example.com"], embedded_domains: ["player.example.com"],
  selectors: {"h1": ["text"], "[data-episode-number]": ["data-episode-number"],
    'input[type="password"]': ["text"], "h1:has(script)": ["text"]},
  metadata_paths: ["partOfSeries.name", "episodeNumber", "__proto__.token"],
  players: ["video"]};
function collect() {
  context.plans = [plan];
  return JSON.parse(vm.runInContext("JSON.stringify(AniPresenceSDK.collect(plans))", context));
}
let result = collect()["example-anime"];
assert.equal(result.selectors.h1[0].text, "Public Anime");
assert.equal(result.selectors["[data-episode-number]"][0].attributes["data-episode-number"], "12.50");
assert.equal(result.metadata.partOfSeries.name, "Structured Anime");
assert.equal(result.players.length, 2);
assert.equal(result.players[1].rate, 1.5);
assert.ok(!JSON.stringify(result).includes("do-not-copy"));
assert.ok(!JSON.stringify(result).includes("form-secret"));
assert.ok(!Object.hasOwn(result.selectors, 'input[type="password"]'));
assert.ok(!Object.hasOwn(result.selectors, "h1:has(script)"));
assert.ok(!Object.hasOwn(result.metadata, "__proto__"));
const ids = result.players.map(p => p.id);
assert.deepEqual(collect()["example-anime"].players.map(p => p.id), ids);
videos[1].onseeking();
assert.equal(collect()["example-anime"].players[1].seek_generation, 1);
videos[1].onloadstart();
assert.notEqual(collect()["example-anime"].players[1].id, ids[1]);
hostname = "player.example.com";
result = collect()["example-anime"];
assert.deepEqual(result.selectors, {});
assert.deepEqual(result.metadata, {});
assert.equal(result.players.length, 2);
hostname = "evil.example.com";
assert.deepEqual(collect(), {});
console.log("SDK collector domain, metadata, player and unsafe-selector checks passed.");
