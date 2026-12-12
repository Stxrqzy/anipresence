// Exercise the shipped extension and CDP readers with ani.pm player DOM values.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const cdp = fs.readFileSync(0, 'utf8');
const content = fs.readFileSync('browser-extension/content.js', 'utf8');
const registry = fs.readFileSync('browser-extension/site-registry.js', 'utf8');
const background = fs.readFileSync('browser-extension/background.js', 'utf8');

for (const [host, ordinal, heading, selected, expected, expectedTitle] of [
  ['ani.pm', '5.', '5. A named episode', '4', 5, 'A named episode'],
  ['ani.pm', '85.', '85.Hate  Among\n the Uchihas', '85', 85, 'Hate Among the Uchihas'],
  ['ani.pm', null, 'Episode 6', null, 6, ''],
  ['www.ani.pm', null, null, '7', 7, ''],
  ['ani.pm', null, 'Movie title', null, null, ''],
  ['ani.pm', null, null, null, null, ''],
  ['ani.pm', null, null, 'e1.token', null, ''],
  ['anipm.pk', '5.', '5. A named episode', '4', 5, 'A named episode'],
  ['ani.nz', '5.', '5. A named episode', '4', 5, 'A named episode'],
  ['ani.vg', '5.', '5. A named episode', '4', 5, 'A named episode'],
  ['ani.nz.evil.test', '5.', '5. A named episode', '4', null, ''],
  ['other.example', '5.', '5. A named episode', '5', null, ''],
  ['www.watchcartoononline.com', null, 'Episode 12', null, 12, ''],
  ['watchcartoononline.com', null, 'Episode 12.5', null, null, ''],
  ['watchcartoononline.com.invalid', null, 'Episode 12', null, null, ''],
]) {
  let report, interval;
  const document = {
    title: 'Watch NARUTO · ani.pm',
    querySelector(selector) {
      if (selector === 'video') return null;
      if (selector === '#youarewatching') return heading && {textContent: heading};
      if (selector === '.ytw-title__n') return ordinal && {textContent: ordinal};
      if (selector === 'h1.ytw-title') return heading && {textContent: heading};
      if (selector.includes('[data-episode-number]')) {
        return selected && {getAttribute: () => selected};
      }
      throw new Error(`Unexpected selector: ${selector}`);
    },
    addEventListener() {},
  };
  const window = {}; window.top = window;
  const ctx = {
    document, window, location: {hostname: host, href: `https://${host}/anime/naruto?ep=e1.token`},
    chrome: {runtime: {sendMessage(msg) { report = msg; }}},
    setInterval(fn) { if (!interval) interval = fn; },
  };
  const cdpReport = vm.runInNewContext(cdp, ctx);
  assert.equal(cdpReport.episode, expected);
  assert.equal(cdpReport.episodeTitle, expectedTitle);
  vm.runInNewContext(registry, ctx);
  vm.runInNewContext(content, ctx);
  assert.equal(report.episode, expected);
  assert.equal(report.episodeTitle, expectedTitle);
  // A SPA page can change its episode without reloading the content script.
  document.querySelector = () => null;
  interval();
  assert.equal(report.episode, null);
  assert.equal(report.episodeTitle, '');
}

// The iframe's video must not replace the top-level page's episode metadata.
let listener;
const ctx = {
  chrome: {
    runtime: {onMessage: {addListener(fn) { listener = fn; }}},
    tabs: {onRemoved: {addListener() {}}},
    alarms: {create() {}, onAlarm: {addListener() {}}},
  },
  setTimeout() { return 1; },
};
vm.createContext(ctx);
vm.runInContext(background, ctx);
const sender = {tab: {id: 1}, frameId: 0};
listener({type: 'report', isTop: true, episode: 5, episodeTitle: 'Episode name', url: 'https://ani.pm/anime/naruto?ep=e1.token'}, sender);
listener({type: 'report', isTop: false, episode: 99, episodeTitle: 'Iframe title', video: {hasVideo: true}}, {...sender, frameId: 1});
assert.equal(vm.runInContext('lastPerTab.get("1").payload.episode', ctx), 5);
assert.equal(vm.runInContext('lastPerTab.get("1").payload.episodeTitle', ctx), 'Episode name');
listener({type: 'report', isTop: true, episode: 6, url: 'https://ani.pm/anime/naruto?ep=e1.token'}, sender);
assert.equal(vm.runInContext('lastPerTab.get("1").payload.episode', ctx), 6);
assert.equal(vm.runInContext('lastPerTab.get("1").payload.episodeTitle', ctx), '');
listener({type: 'report', isTop: true, url: 'https://ani.pm/anime/naruto?ep=e1.token'}, sender);
assert.equal(vm.runInContext('lastPerTab.get("1").payload.episode', ctx), null);
listener({type: 'report', isTop: true, url: 'https://ani.nz/anime/new/episode-1', video: {hasVideo: false}}, sender);
assert.equal(vm.runInContext('lastPerTab.get("1").payload.video.hasVideo', ctx), false);
listener({type: 'report', isTop: true, url: 'https://evil.test'}, {tab: {id: 1}, frameId: 2});
assert.equal(vm.runInContext('lastPerTab.get("1").payload.url', ctx), 'https://ani.nz/anime/new/episode-1');
