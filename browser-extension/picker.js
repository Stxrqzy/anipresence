// One explicitly authorized, short-lived picker. No page-world bridge or code evaluation.
(() => {
  let current = null, finished = null;
  function stop() {
    if (!current) return;
    clearTimeout(current.timer);
    document.removeEventListener("pointermove", current.move, true);
    document.removeEventListener("click", current.click, true);
    document.removeEventListener("keydown", current.key, true);
    current.host.remove();
    current = null;
  }
  function update(action, documentID) {
    if (!action || action.document !== documentID || action.url !== location.href || window !== window.top ||
        typeof action.id !== "string" || !/^[a-f0-9]{32}$/.test(action.id)) { stop(); return; }
    if (finished === action.id) return;
    if (current?.action.id === action.id) {
      clearTimeout(current.timer);
      current.timer = setTimeout(stop, Math.max(1, Math.min(10000, action.ttl || 1)));
      return;
    }
    stop();
    const host = document.createElement("div");
    host.style.cssText = "position:fixed;inset:0;z-index:2147483647;pointer-events:none;";
    const root = host.attachShadow({mode: "closed"});
    const style = document.createElement("style");
    style.textContent = ".notice{position:fixed;top:16px;left:16px;max-width:420px;padding:12px 16px;background:#17131f;color:#fff;border:1px solid #a78bfa;border-radius:10px;font:14px system-ui}.box{position:fixed;border:2px solid #a78bfa;background:#a78bfa22;box-sizing:border-box}";
    const notice = document.createElement("div"); notice.className = "notice";
    const names = {title: "anime title", episode: "episode", episode_title: "episode title",
      anilist_id: "AniList ID", players: "HTML5 video · time, duration and playback"};
    const hint = `AniPresence · Pick ${names[action.field] || "a public element"} · Escape cancels`;
    notice.textContent = hint;
    const inspect = event => {
      let element = event.target;
      if (action.field === "players" && element.tagName !== "VIDEO") {
        element = document.elementsFromPoint(event.clientX, event.clientY).find(node => node.tagName === "VIDEO");
      }
      return {element, selected: globalThis.AniPresenceSDK?.pick(element, action.field, action.attribute)};
    };
    const box = document.createElement("div"); box.className = "box"; box.hidden = true;
    root.append(style, notice, box);
    (document.fullscreenElement || document.documentElement).append(host);
    const finish = result => {
      if (!current || action.url !== location.href) { stop(); return; }
      finished = action.id;
      const message = {type: "developer-result", id: action.id, document: documentID, url: action.url, ...result};
      stop();
      const runtime = globalThis.browser?.runtime || chrome.runtime;
      try { Promise.resolve(runtime.sendMessage(message)).catch(() => {}); } catch (_) {}
    };
    let lastMove = 0;
    const move = event => {
      if (!event.isTrusted || Date.now()-lastMove < 50) return;
      lastMove = Date.now();
      if (location.href !== action.url) { stop(); return; }
      const {element, selected} = inspect(event);
      box.hidden = !selected;
      notice.textContent = hint + (selected
        ? ` · ${selected.selector} · ${selected.matches === 1 ? "unique" : `${selected.matches} matches — narrow selection`}`
        : " · No supported element here");
      if (selected) {
        const rect = element.getBoundingClientRect();
        box.style.cssText = `left:${rect.left}px;top:${rect.top}px;width:${rect.width}px;height:${rect.height}px`;
      }
    };
    const click = event => {
      if (!event.isTrusted) return;
      if (location.href !== action.url) { stop(); return; }
      event.preventDefault(); event.stopImmediatePropagation();
      const {selected} = inspect(event);
      if (!selected) return;
      finish({status: "picked", ...selected});
    };
    const key = event => {
      if (event.isTrusted && event.key === "Escape") {
        event.preventDefault(); event.stopImmediatePropagation(); finish({status: "cancelled"});
      }
    };
    current = {action, host, move, click, key,
      timer: setTimeout(stop, Math.max(1, Math.min(10000, action.ttl || 1)))};
    document.addEventListener("pointermove", move, true);
    document.addEventListener("click", click, true);
    document.addEventListener("keydown", key, true);
  }
  globalThis.AniPresencePicker = Object.freeze({update});
})();
