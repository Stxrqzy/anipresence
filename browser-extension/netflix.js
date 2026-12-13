// Shared by the isolated content reader and the optional CDP snapshot.
// Only small, public player labels cross the bridge. Never read player internals.
function netflixSnapshot() {
  if (!/(^|\.)netflix\.com$/i.test(location.hostname)) return null;
  const id = location.pathname.match(/\/watch\/(\d+)\/?$/)?.[1];
  const key = Symbol.for("AniPresence.netflix.reader");
  const videos = Array.from(document.querySelectorAll("video"));
  const score = v => (v.ended ? -16 : 0) + (v.paused ? 0 : 8) +
    (v.readyState >= 2 ? 4 : 0) + (v.clientWidth > 0 ? 2 : 0) + (v.duration > 300 ? 1 : 0);
  const player = videos.sort((a,b) => score(b)-score(a))[0];
  if (!player || !id || player.ended) {
    if (document[key]) document[key].reset = true;
    return {player, labels: {}};
  }
  const clean = s => typeof s === "string" ? s.replace(/\s+/g," ").trim().slice(0,180) : "";
  const rows = [];
  function add(method, title, label, name="") {
    title = clean(title); label = clean(label);
    if ((!title && !label) || /^netflix$/i.test(title || label)) return;
    rows.push({method, title, label, name:clean(name)});
  }
  const root = document.querySelector('[data-uia="video-title"],[data-uia="player-title"],.watch-video--title,.ellipsize-text.video-title,.watch-video--bottom-controls .ellipsize-text');
  if (root) {
    const heading = root.querySelector("h4,h3,h2,h1,[data-uia='title']");
    const spans = Array.from(root.querySelectorAll("span"), s => clean(s.textContent)).filter(Boolean);
    add("player",heading?.textContent,heading ? spans.join(" ") : root.textContent,spans.length>1 ? spans.at(-1) : "");
    const aria = root.getAttribute("aria-label");
    if (aria) add("accessible", heading?.textContent, aria);
  }
  add("accessible","", player.getAttribute("aria-label"));
  const m = globalThis.navigator?.mediaSession?.metadata;
  if (m) {
    add("media", m.album || m.artist || "", m.title);
    if (m.artist && m.title) add("media",m.title,m.artist);
  }
  for (const script of Array.from(document.querySelectorAll('script[type="application/ld+json"]')).slice(0,4)) {
    try {
      if (script.textContent.length > 65536) continue;
      const obj = JSON.parse(script.textContent);
      for (const item of [].concat(obj?.["@graph"] || obj).slice(0,16)) {
        if (!new RegExp(`/watch/${id}(?:[/?#]|$)`).test(item?.url || "")) continue;
        if (item["@type"] === "TVEpisode" && Number.isInteger(+item.episodeNumber))
          add("structured",item.partOfSeries?.name,`${Number(item.partOfSeason?.seasonNumber) ? "S"+Number(item.partOfSeason.seasonNumber) : ""}E${+item.episodeNumber}`,item.name);
        if (item["@type"] === "Movie") add("movie",item.name,"");
      }
    } catch { /* Optional public JSON-LD. */ }
  }
  add("page","",document.title);
  const old = document[key];
  const changed = old && (old.id !== id || old.player !== player || old.src !== player.currentSrc || old.reset);
  // During SPA navigation the old controls and Media Session can linger.
  const blocked = changed ? old.seen : old?.blocked || [];
  const fresh = rows.filter(r => !blocked.includes(JSON.stringify(r)));
  const explicit = r => /(?:\b(?:e|ep|episode|épisode|episodio|folge|capítulo|bölüm)\.?\s*\d|[0-9]e\d|第\s*\d+\s*話|\d+\s*화|(?:OVA|Special)\s*\d)/iu.test(r.label);
  let labels = fresh.find(explicit) || fresh.find(r=>r.method==="movie") || fresh[0];
  if (!changed && old?.labels && (!labels || (!explicit(labels) &&
      (labels.title === old.labels.title || labels.method==="page" && labels.label.includes(old.labels.title)))))
    labels = old.labels;
  document[key] = {id,player,src:player.currentSrc,labels,blocked,seen:rows.map(r=>JSON.stringify(r)).concat(
    labels ? [JSON.stringify(labels)] : [])};
  if (player !== old?.player) {
    player.addEventListener("emptied", () => {
      if (document[key]?.player === player) document[key].reset = true;
    });
  }
  return {player, labels:labels || {}};
}
