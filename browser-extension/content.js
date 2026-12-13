// AniPresence Bridge — content script.
//
// Runs in every frame and reports the raw player state to the background
// worker, which batches the tabs into one POST per cadence. This works for a
// normally-launched browser window (any profile), which is the whole point:
// the desktop app never needs a CDP debug port when the extension is around.

(() => {
  const REPORT_INTERVAL = 3000;
  const MAX_URL = 2000;
  // Captured in this script, so old tabs are detectable after an extension update.
  const READER_VERSION = "2.1.0";
  let extensionPlans = [];
  let extensionPlansAt = 0;

  function runtime() {
    if (typeof browser !== "undefined" && browser.runtime) return browser.runtime;
    return chrome.runtime;
  }

  function readVideo(v) {
    if (!v) return { hasVideo: false };
    const state = globalThis.AniPresenceSDK.playerState(v);
    return {
      hasVideo: true,
      currentTime: Number(v.currentTime) || 0,
      duration:
        Number.isFinite(v.duration) && v.duration > 0 ? v.duration : 0,
      paused: !!v.paused,
      ended: !!v.ended,
      playbackRate: v.playbackRate || 1,
      readyState: v.readyState || 0,
      seeking: !!v.seeking,
      playerID: state.id,
      seekGeneration: state.seeks,
      sampledAt: performance.now() / 1000,
    };
  }

  // Keep this reader in sync with PAGE_INFO_JS in src/core/controller.py.
  function readEpisode() {
    if (globalThis.AniPresenceSites.watchcartoononline.includes(location.hostname)) {
      const selection = document.querySelector('#youarewatching');
      const match = selection && selection.textContent.trim().match(/^Episode\s+([1-9]\d{0,3})$/i);
      return match ? Number(match[1]) : null;
    }
    if (!globalThis.AniPresenceSites.anipm.includes(location.hostname)) return null;
    const ordinal = document.querySelector('.ytw-title__n');
    const heading = document.querySelector('h1.ytw-title');
    const current = document.querySelector(
      '[data-episode-number].is-current, [data-episode-number][aria-current="true"], ' +
      '[data-episode-number]:has([aria-current="true"])'
    );
    // The heading remains mounted even when the playlist is filtered/virtualized.
    const text = ordinal ? ordinal.textContent.trim().replace(/\.$/, '') : '';
    const match = heading && heading.textContent.match(/^Episode\s+(\d{1,4})\b/i);
    const raw = text || (match && match[1]) ||
      (current && current.getAttribute('data-episode-number'));
    if (!/^\d{1,4}$/.test(raw || '')) return null;
    const episode = Number(raw);
    return episode > 0 ? episode : null;
  }

  function readAniPmEpisodeTitle() {
    if (!globalThis.AniPresenceSites.anipm.includes(location.hostname)) return '';
    const heading = document.querySelector('h1.ytw-title');
    const ordinal = document.querySelector('.ytw-title__n');
    // ani.pm includes an ordinal only for a named episode. Plain "Episode N"
    // headings and movie/series titles must not become episode names.
    if (!heading || !ordinal) return '';
    const text = heading.textContent.trim();
    const prefix = ordinal.textContent.trim();
    if (!prefix || !text.startsWith(prefix)) return '';
    return text.slice(prefix.length).replace(/\s+/g, ' ').trim().slice(0, 128);
  }

  let observed = null;
  const documentID = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random()}`;
  function snapshot() {
    // Keep event listeners bound to the current player element.
    const netflix = typeof netflixSnapshot === "function" && netflixSnapshot();
    const v = netflix ? netflix.player : document.querySelector("video");
    if (v !== observed) {
      observed = v;
      if (v) {
        ["play", "pause", "seeked", "ended", "loadedmetadata", "emptied"].forEach((evt) =>
          v.addEventListener(evt, sendNow)
        );
      }
    }
    return {
      type: "report",
      readerVersion: READER_VERSION,
      documentID,
      isTop: window === window.top,
      url: location.href.slice(0, MAX_URL),
      title: document.title || "",
      episode: readEpisode(),
      episodeTitle: readAniPmEpisodeTitle(),
      netflix: netflix?.labels,
      visibility: document.visibilityState || "hidden",
      focused: document.hasFocus ? document.hasFocus() : false,
      video: readVideo(v),
      extensionData: globalThis.AniPresenceSDK?.collect(Date.now()-extensionPlansAt < 15000 ? extensionPlans : []) || {},
    };
  }

  function sendNow() {
    const rt = runtime();
    const msg = snapshot();
    try {
      if (typeof browser !== "undefined") {
        rt.sendMessage(msg).catch(() => {});
      } else {
        rt.sendMessage(msg, () => void chrome.runtime.lastError);
      }
    } catch (_) {
      // Background worker busy/suspended — the interval retries shortly.
    }
  }

  setInterval(sendNow, REPORT_INTERVAL);
  sendNow();
  document.addEventListener("visibilitychange", sendNow);

  // Closed Shadow DOM isolates controls from site CSS and avoids exposing state
  // through page-owned globals. Bridge credentials never enter this script.
  let overlayHost = null, overlayRoot = null, overlayState = null, overlayUntil = 0;
  let overlayNotice = null, overlayTitle = null, overlayProgress = null;
  let noticeUntil = 0;
  let hiddenSession = null;

  function hideOverlay() {
    if (!overlayHost) return;
    overlayHost.hidden = true;
    overlayHost.style.setProperty("display", "none", "important");
    overlayTitle.textContent = overlayProgress.textContent = overlayNotice.textContent = "";
  }
  const autoSkipped = new Set();
  const overlayButtons = [];
  function mountOverlay() {
    if (overlayHost) return;
    overlayHost = document.createElement("div");
    overlayHost.style.cssText = "all:initial;position:fixed;right:16px;bottom:16px;z-index:2147483647";
    overlayRoot = overlayHost.attachShadow({mode: "closed"});
    const style = document.createElement("style");
    style.textContent = `.panel{font:13px/1.5 system-ui,sans-serif;color:var(--ap-ink,#f5f3ff);background:var(--ap-bg,#14131ff2);
      border:1px solid #776b9b;border-radius:16px;box-shadow:0 8px 32px #0006;padding:14px;width:min(310px,calc(100vw - 64px))}
      strong{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}small{color:#c4bbdb}
      .buttons{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
      button{font:inherit;border:1px solid #625775;border-radius:9px;background:#272135;color:#fff;padding:5px 9px;cursor:pointer}
      button:focus-visible{outline:2px solid #b8a5ff}button:disabled{opacity:.5}
      .notice{font-size:11px;min-height:16px;margin-top:6px;color:#d1c4ed}`;
    overlayRoot.append(style);
    const panel = document.createElement("section"); panel.className = "panel"; panel.setAttribute("aria-label", "AniPresence controls");
    const brand = document.createElement("small"); brand.textContent = "AniPresence";
    overlayTitle = document.createElement("strong"); overlayProgress = document.createElement("div");
    const buttons = document.createElement("div"); buttons.className = "buttons";
    for (const [label, command] of [["Play / pause", "togglePause"], ["Bookmark", "bookmark"], ["Details", "openDetails"],
      ["Skip interval", "skip"], ["Disable auto for title", "autoSkip"], ["Theme", "theme"], ["Move", "position"], ["Hide site", "hide"]]) {
      const button = document.createElement("button"); button.textContent = label; button.type = "button";
      button.addEventListener("click", async event => {
        if (!event.isTrusted || !overlayState) return;
        overlayButtons.forEach(b => b.disabled = true); overlayNotice.textContent = "Working…";
        noticeUntil = Date.now() + 20000;
        try {
          const result = await runtime().sendMessage({type: "overlay-command", command,
            session: overlayState.session, document: documentID});
          overlayNotice.textContent = result?.status === "done" ? "Done" : result?.error || "Desktop unavailable";
          if (command === "hide" && result?.status === "done") { hideOverlay(); hiddenSession = overlayState?.session; }
        } catch (_) { overlayNotice.textContent = "Desktop unavailable. Reconnecting…"; }
        noticeUntil = Date.now() + 5000;
        overlayButtons.forEach(b => b.disabled = false);
      });
      button.dataset.command = command; overlayButtons.push(button); buttons.append(button);
    }
    overlayNotice = document.createElement("div"); overlayNotice.className = "notice"; overlayNotice.setAttribute("aria-live", "polite");
    panel.append(brand, overlayTitle, overlayProgress, buttons, overlayNotice); overlayRoot.append(panel);
    (document.fullscreenElement || document.documentElement).append(overlayHost);
  }
  runtime().onMessage?.addListener((msg, sender, respond) => {
    if (msg?.type === "extension-plans") {
      extensionPlans = Array.isArray(msg.plans) ? msg.plans.slice(0, 64) : [];
      extensionPlansAt = Date.now();
      return false;
    }
    if (msg?.type === "developer-picker") {
      const action = msg.action;
      const authorized = action && Date.now()-extensionPlansAt < 15000 &&
        extensionPlans.some(plan => plan.id === action.identity && plan.plan === action.plan &&
          plan.scope === action.scope && plan.domains?.includes(location.hostname));
      globalThis.AniPresencePicker?.update(authorized ? action : null, documentID);
      return false;
    }
    if (!msg || msg.document !== documentID) return false;
    if (msg.type === "validate-document") {
      respond({valid: msg.url === location.href}); return false;
    }
    if (msg.type === "validate-overlay") {
      respond({valid: msg.url === location.href && msg.session === overlayState?.session});
      return false;
    }
    if (msg.type === "player-command" && ["togglePause", "seek", "seekTo"].includes(msg.command)) {
      if (msg.url !== location.href) { respond({status: "error", error: "Player page changed"}); return false; }
       const video = msg.playerID ? globalThis.AniPresenceSDK.findPlayer(msg.playerID) : document.querySelector("video");
      if (!video) { respond({status: "error", error: "Player unavailable"}); return false; }
      if (msg.command === "seek" || msg.command === "seekTo") {
        const restore = msg.command === "seekTo";
        const range = restore ? {start: 0, end: msg.position, duration: msg.duration} : msg.interval;
        if (!range || ![range.start, range.end, range.duration, video.duration].every(Number.isFinite) ||
            range.start < 0 || range.end < 0 || (restore ? range.end >= video.duration : range.end > video.duration) ||
            Math.abs(range.duration - video.duration) > 2 ||
            (!restore && (range.end <= range.start || range.end-range.start > 300 ||
                          video.currentTime < range.start || video.currentTime >= range.end))) {
          respond({status: "error", error: "Requested position no longer matches this video"}); return false;
        }
        let seekable = false;
        for (let i = 0; i < video.seekable.length; i++) {
          if (video.seekable.start(i) <= range.end && video.seekable.end(i) >= range.end) seekable = true;
        }
        if (!seekable) { respond({status: "error", error: "That interval is not currently seekable"}); return false; }
        let finished = false;
        const finish = () => {
          if (finished) return;
          finished = true; clearTimeout(timeout); video.removeEventListener("seeked", finish);
          sendNow();
          respond(!video.seeking && Math.abs(video.currentTime-range.end) <= 2
            ? {status: "done"} : {status: "error", error: "Player did not confirm the seek"});
        };
        const timeout = setTimeout(finish, 3000);
        video.addEventListener("seeked", finish, {once: true});
        try { video.currentTime = range.end; }
        catch (_) { finish(); }
        return true;
      }
      Promise.resolve(video.paused ? video.play() : video.pause()).then(() => {
        sendNow(); respond({status: "done"});
      }, () => respond({status: "error", error: "The player refused this action"}));
      return true;
    }
    if (msg.type !== "overlay-state" || window !== window.top) return false;
    overlayState = msg.state && msg.state.url === location.href ? msg.state : null;
    if (!overlayState || overlayState.session === hiddenSession) {
      hideOverlay(); return false;
    }
    mountOverlay(); overlayUntil = Date.now() + 20000; overlayHost.hidden = false;
    overlayHost.style.removeProperty("display");
    overlayHost.style.left = overlayState.positionSide === "left" ? "16px" : "auto";
    overlayHost.style.right = overlayState.positionSide === "left" ? "auto" : "16px";
    overlayHost.style.setProperty("--ap-bg", overlayState.theme === "light" ? "#faf8fff5" : "#14131ff2");
    overlayHost.style.setProperty("--ap-ink", overlayState.theme === "light" ? "#242033" : "#f5f3ff");
    overlayTitle.textContent = overlayState.title || "AniPresence";
    overlayProgress.textContent = `Episode ${overlayState.unit || "unknown"}`;
    overlayButtons[0].hidden = overlayState.kind !== "ANIME";
    overlayButtons.find(b => b.dataset.command === "skip").hidden = !overlayState.skip;
    const auto = overlayButtons.find(b => b.dataset.command === "autoSkip");
    auto.hidden = overlayState.kind !== "ANIME" || overlayState.autoSkip === undefined;
    auto.textContent = overlayState.autoAllowed ? "Disable auto for title" : "Allow auto for title";
    auto.title = "Per-title permission; automatic skipping must also be enabled in the desktop settings.";
    if (overlayState.skip) {
      if (Date.now() > noticeUntil)
        overlayNotice.textContent = `AniSkip · ${overlayState.skip.category} · duration-validated community timing`;
      const key = `${overlayState.session}:${overlayState.skip.start}:${overlayState.skip.end}`;
      if (overlayState.autoSkip && !autoSkipped.has(key)) {
        autoSkipped.add(key);
        if (autoSkipped.size > 100) autoSkipped.delete(autoSkipped.values().next().value);
        runtime().sendMessage({type: "overlay-command", command: "skip", automatic: true,
          session: overlayState.session, document: documentID}).catch(() => {});
      }
    } else if (Date.now() > noticeUntil) {
      overlayNotice.textContent = "";
    }
    return false;
  });
  document.addEventListener("fullscreenchange", () => {
    if (overlayHost) (document.fullscreenElement || document.documentElement).append(overlayHost);
  });
  setInterval(() => {
    if (overlayHost && (Date.now() > overlayUntil || overlayState?.url !== location.href)) hideOverlay();
  }, 3000);
})();
