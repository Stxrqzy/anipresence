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
    notice.textContent = "AniPresence Developer Studio · Click a public title or episode element. Escape cancels.";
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
      const selected = globalThis.AniPresenceSDK?.pick(event.target);
      box.hidden = !selected;
      if (selected) {
        const rect = event.target.getBoundingClientRect();
        box.style.cssText = `left:${rect.left}px;top:${rect.top}px;width:${rect.width}px;height:${rect.height}px`;
      }
    };
    const click = event => {
      if (!event.isTrusted) return;
      if (location.href !== action.url) { stop(); return; }
      const selected = globalThis.AniPresenceSDK?.pick(event.target);
      if (!selected) return;
      event.preventDefault(); event.stopImmediatePropagation();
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
