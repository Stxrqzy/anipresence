// AniPresence Plugin SDK collector. Data instructions only: no eval or fetch.
(() => {
  const MAX_TEXT = 4096;
  const ATTRIBUTES = new Set(["content", "title", "aria-label", "data-episode-number", "data-anime-title", "datetime"]);
  const BLOCKED = new Set(["SCRIPT", "STYLE", "FORM", "INPUT", "TEXTAREA", "IFRAME", "OBJECT", "EMBED"]);
  const playerIDs = new WeakMap();
  const frameID = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random()}`;
  let nextPlayer = 0;
  function playerState(video) {
    let state = playerIDs.get(video);
    if (!state) {
      state = {id: `${frameID}:${++nextPlayer}`, seeks: 0};
      playerIDs.set(video, state);
      video.addEventListener("seeking", () => state.seeks++);
      video.addEventListener("loadstart", () => {
        state.id = `${frameID}:${++nextPlayer}`;
        state.seeks = 0;
      });
    }
    return state;
  }

  function findPlayer(id) {
    for (const video of document.getElementsByTagName("video")) {
      if (playerIDs.get(video)?.id === id) return video;
    }
    return null;
  }
  const finite = (n, low, high) => typeof n === "number" && Number.isFinite(n) && n >= low && n <= high;

  function publicElement(element) {
    if (!element) return false;
    for (let parent = element; parent; parent = parent.parentElement) {
      if (BLOCKED.has(parent.tagName) || parent.isContentEditable) return false;
    }
    return true;
  }

  function text(element) {
    if (!publicElement(element)) return "";
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        if (BLOCKED.has(node.tagName) || node.isContentEditable) return NodeFilter.FILTER_REJECT;
        return node.nodeType === 3 ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
      }
    });
    let value = "", count = 0, node;
    while ((node = walker.nextNode()) && count++ < 2048 && value.length < MAX_TEXT) {
      value += " " + (node.textContent || "").slice(0, MAX_TEXT-value.length);
    }
    return value.replace(/\s+/g, " ").trim().slice(0, MAX_TEXT);
  }

  function validSelector(value) {
    return typeof value === "string" && value.length > 0 && value.length <= 200 &&
      /^[a-zA-Z0-9_.#* >,\[\]="'\-\s]+$/.test(value) &&
      !/\b(input|textarea|form|script|style|iframe|object|embed)\b/i.test(value);
  }

  function pick(element, field = "title", attribute = "text") {
    if (!publicElement(element) || typeof element.tagName !== "string") return null;
    const player = field === "players";
    if (player && !(element instanceof HTMLVideoElement)) return null;
    if (attribute !== "text" && !ATTRIBUTES.has(attribute)) return null;
    let path = "", fallback = null;
    for (let current = element, depth = 0; current && depth < 6; current = current.parentElement, depth++) {
      const tag = current.tagName.toLowerCase();
      if (!/^[a-z][a-z0-9-]*$/.test(tag)) break;
      const classes = Array.from(current.classList || []).filter(name => /^[a-zA-Z_][a-zA-Z0-9_-]{0,39}$/.test(name)).slice(0, 2);
      const active = current.getAttribute?.("aria-current") === "true" ? '[aria-current="true"]' : "";
      path = tag + classes.map(name => "."+name).join("") + active + (path ? " > "+path : "");
      if (!validSelector(path)) break;
      const matches = document.querySelectorAll(path);
      if (matches.length >= 1 && matches.length <= 8 && Array.from(matches).includes(element)) {
        const result = {selector: path, matches: matches.length, attribute, text: ""};
        if (player) result.player_id = playerState(element).id;
        else result.text = attribute === "text" ? text(element) : (element.getAttribute(attribute) || "").slice(0, MAX_TEXT);
        if (matches.length === 1) return result;
        fallback ||= result;
      }
    }
    return fallback;
  }

  function metadata(paths) {
    const result = Object.create(null);
    if (!Array.isArray(paths) || !paths.length) return result;
    const script = document.querySelector('script[type="application/ld+json"]');
    if (!script || script.textContent.length > 128000) return result;
    let raw;
    try { raw = JSON.parse(script.textContent); } catch (_) { return result; }
    for (const path of paths.slice(0, 48)) {
      if (typeof path !== "string" || path.length > 200) continue;
      const parts = path.split(".");
      if (parts.length > 8 || parts.some(p => !/^[a-zA-Z0-9_@-]+$/.test(p) ||
          ["__proto__", "prototype", "constructor"].includes(p))) continue;
      let value = raw;
      for (const part of parts) {
        if (!value || typeof value !== "object" || !Object.hasOwn(value, part)) { value = null; break; }
        value = value[part];
      }
      if (!["string", "number"].includes(typeof value) || typeof value === "number" && !Number.isFinite(value)) continue;
      let target = result, conflict = false;
      for (const part of parts.slice(0, -1)) {
        if (Object.hasOwn(target, part) && typeof target[part] !== "object") { conflict = true; break; }
        target = target[part] ||= Object.create(null);
      }
      if (!conflict) target[parts.at(-1)] = String(value).slice(0, MAX_TEXT);
    }
    return result;
  }

  function collect(plans) {
    const result = Object.create(null);
    const deadline = performance.now() + 25;
    let accepted = 0;
    for (const plan of (Array.isArray(plans) ? plans : []).slice(0, 64)) {
      if (!plan || typeof plan.id !== "string" || !/^[a-z][a-z0-9-]{2,63}$/.test(plan.id) ||
          typeof plan.plan !== "string" || !/^[a-f0-9]{64}$/.test(plan.plan)) continue;
      const top = Array.isArray(plan.domains) && plan.domains.includes(location.hostname);
      const embedded = Array.isArray(plan.embedded_domains) && plan.embedded_domains.includes(location.hostname);
      if (!top && !embedded || accepted++ >= 8 || performance.now() > deadline) continue;
      const output = {plan: plan.plan, scope: typeof plan.scope === "string" ? plan.scope.slice(0, 32) : "",
        selectors: Object.create(null), metadata: Object.create(null), players: []};
      if (top) {
        for (const [selector, attributes] of Object.entries(plan.selectors || {}).slice(0, 48)) {
          if (!validSelector(selector) || !Array.isArray(attributes) || performance.now() > deadline) continue;
          try {
            const selected = [];
            for (const element of document.querySelectorAll(selector)) {
               if (selected.length >= 8 || performance.now() > deadline) break;
               if (!publicElement(element)) continue;
              selected.push({text: attributes.includes("text") ? text(element) : "",
                attributes: Object.fromEntries(attributes.filter(a => ATTRIBUTES.has(a)).map(a =>
                  [a, (element.getAttribute(a) || "").slice(0, MAX_TEXT)]))});
            }
            output.selectors[selector] = selected;
          } catch (_) { /* Invalid/detached DOM is a no-match, never executable code. */ }
        }
        output.metadata = metadata(plan.metadata_paths);
      }
      const seen = new Set();
      for (const selector of (Array.isArray(plan.players) ? plan.players : []).slice(0, 8)) {
        if (!validSelector(selector) || performance.now() > deadline) continue;
        try {
          for (const video of document.querySelectorAll(selector)) {
            if (output.players.length >= 16) break;
            if (!(video instanceof HTMLVideoElement) || !publicElement(video) || seen.has(video) ||
                !finite(video.currentTime, 0, 864000) || !finite(video.duration, .001, 864000) ||
                !finite(video.playbackRate, .1, 16)) continue;
            seen.add(video);
            const state = playerState(video);
            output.players.push({id: state.id, frame_url: location.href.slice(0, 4096),
              sampled_at: performance.now()/1000, seek_generation: state.seeks, ready_state: video.readyState,
              position: video.currentTime, duration: video.duration, paused: !!video.paused,
              ended: !!video.ended, seeking: !!video.seeking, rate: video.playbackRate});
          }
        } catch (_) { /* A page may replace its player during collection. */ }
      }
      result[plan.id] = output;
      // Bound report size before it enters the shared browser bridge.
      if (new TextEncoder().encode(JSON.stringify(result)).length > 120000) { delete result[plan.id]; break; }
    }
    return result;
  }
  globalThis.AniPresenceSDK = Object.freeze({collect, pick, playerState, findPlayer});
})();
