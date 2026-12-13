import { cloud, configured } from "./oauth.js";
import { paired } from "./paired.js";
import { fields as FIELDS, graphql } from "../backend/provider.mjs";
const DAY = 86400;
const now = () => Math.floor(Date.now() / 1000);
const random = () => Array.from(crypto.getRandomValues(new Uint8Array(32)), b => b.toString(16).padStart(2, "0")).join("");
const json = (body, status = 200, headers = {}) => new Response(JSON.stringify(body), {
  status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...headers }
});
class HttpError extends Error { constructor(status, message) { super(message); this.status = status; } }
export async function digest(value) {
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value))),
    b => b.toString(16).padStart(2, "0")).join("");
}
async function key(env) {
  if (!env.TOKEN_KEY || env.TOKEN_KEY.length < 32) throw new HttpError(503, "Companion encryption key is not configured.");
  return crypto.subtle.importKey("raw", await crypto.subtle.digest("SHA-256", new TextEncoder().encode(env.TOKEN_KEY)), "AES-GCM", false, ["encrypt", "decrypt"]);
}
export async function encrypt(value, env) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const data = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, await key(env), new TextEncoder().encode(value));
  return btoa(String.fromCharCode(...iv, ...new Uint8Array(data)));
}
async function decrypt(value, env) {
  const bytes = Uint8Array.from(atob(value), c => c.charCodeAt(0));
  return new TextDecoder().decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: bytes.slice(0, 12) }, await key(env), bytes.slice(12)));
}
async function anilist(query, variables = {}, token = "") {
  const response = await graphql(query,variables,token);
  if (!response.ok) {
    const detail = await response.text();
    const edgeCode = detail.match(/error code:\s*(\d+)/i)?.[1];
    if (response.status === 401 || [400,403].includes(response.status) && !edgeCode && /invalid token|unauthenticated/i.test(detail))
      throw new HttpError(401,"AniList authorization expired. Reconnect your account.");
    if (response.status === 429) throw new HttpError(503, "AniList rate limit reached. Try again shortly.");
    throw new HttpError(502, `AniList could not accept the companion request (HTTP ${response.status}${edgeCode ? `, edge ${edgeCode}` : ""}). Please retry shortly.`);
  }
  const body = await response.json();
  if (body.errors?.some(e=>e.status===401 || /invalid token|unauthenticated/i.test(e.message)))
    throw new HttpError(401,"Reconnect your AniList account.");
  if (body.errors?.length) throw new HttpError(502, "AniList rejected the request. Reconnect your account if it has expired.");
  return body.data;
}
export function mediaEntry(media) {
  if (media.type !== undefined && media.type !== "ANIME") throw new HttpError(400, "Expected anime metadata.");
  const trailer = media.trailer || {};
  const valid = /^[\w-]{1,80}$/.test(trailer.id || "");
  return { anilist_id: media.id, media_type: "ANIME", title: media.title?.english || media.title?.romaji || media.title?.native || "Unknown",
    cover: media.coverImage?.large || "", banner_url: media.bannerImage || "", episodes: media.episodes,
    genres: media.genres || [], mean_score: media.meanScore, format: media.format, season_year: media.seasonYear,
    studios: media.studios?.nodes?.map(s => s.name) || [], media_status: media.status,
    airing_at: media.nextAiringEpisode?.airingAt, next_episode: media.nextAiringEpisode?.episode,
    trailer_url: valid && trailer.site === "youtube" ? `https://www.youtube.com/watch?v=${trailer.id}` :
      valid && trailer.site === "dailymotion" ? `https://www.dailymotion.com/video/${trailer.id}` : "" };
}
async function refreshLibrary(env, account, token) {
  const data = await anilist(`query ($id:Int) { MediaListCollection(userId:$id,type:ANIME) {
    lists { entries { status progress score(format:POINT_100) media { ${FIELDS} } } } } }`, { id: account.anilist_id || account.id }, token);
  const entries = new Map();
  for (const list of data.MediaListCollection?.lists || []) for (const e of list.entries || []) {
    if (e.media) entries.set(e.media.id, { ...mediaEntry(e.media), status: e.status, progress: e.progress, score: e.score });
  }
  const library = [...entries.values()];
  await env.DB.prepare("UPDATE accounts SET library=?,synced_at=? WHERE id=?").bind(JSON.stringify(library), now(), account.id).run();
  return library;
}
async function withAccountLock(env, account, work) {
  const lease = random();
  const locked = await env.DB.prepare("UPDATE accounts SET sync_lease=?,sync_until=? WHERE id=? AND sync_until<? RETURNING id")
    .bind(lease, now() + 90, account.id, now()).first();
  if (!locked) throw new HttpError(409, "Another device is syncing this account. Retry shortly.");
  try {
    const fresh = await env.DB.prepare("SELECT * FROM accounts WHERE id=?").bind(account.id).first();
    return await work(fresh);
  } finally {
    await env.DB.prepare("UPDATE accounts SET sync_lease='',sync_until=0 WHERE id=? AND sync_lease=?").bind(account.id, lease).run();
  }
}
async function seasonCatalogue(season, year, page) {
  const cache = typeof caches !== "undefined" ? caches.default : null;
  const cacheKey = new Request(`https://anipresence-cache.invalid/season/${season}/${year}/${page}`);
  const cached = cache && await cache.match(cacheKey);
  if (cached) return cached.json();
  const data = await anilist(`query ($season:MediaSeason,$year:Int,$page:Int) {
    Page(page:$page,perPage:40) { pageInfo { hasNextPage } media(type:ANIME,season:$season,seasonYear:$year,isAdult:false,sort:POPULARITY_DESC) { ${FIELDS} } }
  }`, { season, year, page });
  if (cache) await cache.put(cacheKey, new Response(JSON.stringify(data), { headers: { "Cache-Control": "public,max-age=600" } }));
  return data;
}
async function session(env, accountId) {
  const value = random();
  await env.DB.prepare("INSERT INTO sessions(hash,account_id,expires) VALUES(?,?,?)").bind(await digest(value), accountId, now() + 30 * DAY).run();
  return value;
}
const pairTools = {digest,random,decrypt,json,body,HttpError,session};
async function authenticate(request, env) {
  const bearer = request.headers.get("Authorization")?.match(/^Bearer ([a-f0-9]{64})$/)?.[1];
  const cookie = request.headers.get("Cookie")?.match(/(?:^|;\s*)ap_session=([a-f0-9]{64})(?:;|$)/)?.[1];
  const managed = request.headers.has("X-AP-Profile") || /(?:^|;\s*)__Host-ap_pairs=/.test(request.headers.get("Cookie") || "");
  const hash = bearer ? await digest(bearer) : managed ? await paired(request,env,pairTools) : cookie && await digest(cookie);
  if (!hash) throw new HttpError(401, "Pair this device from AniPresence desktop.");
  const account = await env.DB.prepare(`SELECT a.* FROM accounts a JOIN sessions s ON a.id=s.account_id
    WHERE s.hash=? AND s.expires>?`).bind(hash, now()).first();
  if (!account) throw new HttpError(401, "Your session expired. Pair this device again.");
  return { ...account, sessionHash: hash };
}
async function body(request, limit = 65536) {
  if (!request.headers.get("Content-Type")?.startsWith("application/json")) throw new HttpError(415, "Expected JSON.");
  if (Number(request.headers.get("Content-Length")) > limit) throw new HttpError(413, "Request too large.");
  const reader = request.body?.getReader(); let size = 0, text = ""; const decoder = new TextDecoder();
  if (!reader) return {};
  for (;;) {
    const { done, value } = await reader.read(); if (done) break;
    size += value.byteLength;
    if (size > limit) { await reader.cancel(); throw new HttpError(413, "Request too large."); }
    text += decoder.decode(value, { stream: true });
  }
  try { return JSON.parse(text + decoder.decode()); } catch { throw new HttpError(400, "Invalid JSON."); }
}
export function preferences(value) {
  const result = {};
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new HttpError(400, "Invalid preferences.");
  for (const field of ["favorite_genres", "avoid_genres"]) {
    result[field] = [...new Set((Array.isArray(value[field]) ? value[field] : []).filter(v => typeof v === "string" && v.length < 60))].slice(0, 30);
  }
  result.feedback = {};
  for (const [id, item] of Object.entries(value.feedback || {}).slice(-400)) {
    if (/^[1-9]\d{0,8}$/.test(id) && ["like", "hide", "less", "watched", "dismiss", "more"].includes(item?.vote))
      result.feedback[id] = { vote: item.vote, genres: (Array.isArray(item.genres) ? item.genres : []).filter(g => typeof g === "string" && g.length < 60).slice(0, 15) };
  }
  if (["dark", "light", "system", "oled"].includes(value.theme)) result.theme = value.theme;
  if (["ani.pm", "Crunchyroll", "Netflix", "HIDIVE"].includes(value.streaming_site)) result.streaming_site = value.streaming_site;
  result.notifications = value.notifications === true;
  return result;
}
export function rank(entries, library, prefs) {
  const weights = new Map(), add = (g, w) => weights.set(g, (weights.get(g) || 0) + w);
  for (const e of library) {
    let weight = e.score ? (e.score - 60) / 20 : ({ COMPLETED: 1.4, CURRENT: .8, REPEATING: 2, DROPPED: -2 }[e.status] || 0);
    if (e.status === "DROPPED") weight = Math.min(-1, weight);
    for (const g of e.genres || []) add(g, weight);
  }
  for (const g of prefs.favorite_genres || []) add(g, 4);
  for (const e of Object.values(prefs.feedback || {})) for (const g of e.genres || []) add(g, ["like","more"].includes(e.vote) ? 2 : -2);
  const saved = new Set(library.map(e => e.anilist_id));
  return entries.filter(e => !saved.has(e.anilist_id) && !["hide","watched","less","dismiss"].includes(prefs.feedback?.[e.anilist_id]?.vote) &&
    !e.genres.some(g => (prefs.avoid_genres || []).includes(g))).map(e => {
      const matches = e.genres.filter(g => (weights.get(g) || 0) > 0).sort((a, b) => weights.get(b) - weights.get(a)).slice(0, 2);
      return { ...e, affinity: e.genres.reduce((sum, g) => sum + Math.max(-5, Math.min(5, weights.get(g) || 0)), 0) / Math.sqrt(e.genres.length || 1) +
          ((e.mean_score || 60) - 60) / 25,
        suggestion_reason: matches.length ? `Matches your taste in ${matches.join(" & ")}` : "A popular pick to explore your taste" };
    }).sort((a, b) => b.affinity - a.affinity);
}
async function route(request, env) {
  const url = new URL(request.url), path = url.pathname;
  if (!path.startsWith("/api/")) return env.ASSETS.fetch(request);
  if (request.method !== "GET" && request.method !== "POST") throw new HttpError(405, "Method not allowed.");
  const origin = request.headers.get("Origin");
  if (origin && origin !== url.origin) throw new HttpError(403, "Cross-origin requests are not accepted.");
  if (path.startsWith("/api/paired/")) return paired(request,env,pairTools);
  if (env.ENABLE_WEB_OAUTH!=="true" && ["/api/cloud/login","/api/cloud/callback"].includes(path))
    throw new HttpError(410,"Use Pair device in AniPresence desktop to sign in.");
  if (path.startsWith("/api/cloud/")) return cloud(request,env,
    {digest,encrypt,decrypt,random,json,body,HttpError,preferences,mediaEntry});
  if (path === "/api/health" && request.method === "GET") return json({ service: "AniPresence", version: "4.1.2", companion:"2.0", transport: "client-direct",
    multi_pairing:true,oauth: !!(env.ENABLE_WEB_OAUTH==="true" && configured(env) &&
      url.protocol==="https:" && env.COMPANION_ORIGIN===url.origin) });
  if (path === "/api/connect" && request.method === "POST") {
    const input = await body(request), token = input.token;
    if (typeof token !== "string" || token.length < 10 || token.length > 4096) throw new HttpError(400, "Connect AniList on your desktop first.");
    if (input.transport === "client-direct") {
      // AniList blocks shared Cloudflare egress. Clients validate Viewer directly.
      // The credential itself is the vault capability; asserted profile fields
      // MUST NOT select another account's records or sessions.
      if (typeof input.account !== "string" || !/^[\w-]{1,64}$/.test(input.account) ||
          !Number.isSafeInteger(input.user_id) || input.user_id <= 0) throw new HttpError(400, "Invalid AniList profile.");
      const hash = await digest(token);
      let vault = await env.DB.prepare("SELECT * FROM accounts WHERE credential_hash=?").bind(hash).first();
      if (!vault) {
        const legacy = await env.DB.prepare("SELECT * FROM accounts WHERE id=? AND credential_hash IS NULL").bind(input.user_id).first();
        if (legacy && await digest(await decrypt(legacy.token, env)) === hash) {
          await env.DB.prepare("UPDATE accounts SET credential_hash=?,anilist_id=? WHERE id=?").bind(hash, input.user_id, legacy.id).run();
          vault = { ...legacy, anilist_id: input.user_id };
        }
      }
      if (!vault) {
        await env.DB.prepare(`INSERT INTO accounts(username,token,credential_hash,anilist_id) VALUES(?,?,?,?)
          ON CONFLICT(credential_hash) DO NOTHING`).bind(input.account, await encrypt(token, env), hash, input.user_id).run();
        vault = await env.DB.prepare("SELECT * FROM accounts WHERE credential_hash=?").bind(hash).first();
      }
      if (vault.username.toLowerCase() !== input.account.toLowerCase() || vault.anilist_id !== input.user_id)
        throw new HttpError(409, "This credential is already paired to a different profile. Reconnect AniList.");
      return json({ token: await session(env, vault.id), account: vault.username, transport: "client-direct" });
    }
    const { Viewer: viewer } = await anilist("query { Viewer { id name } }", {}, token);
    if (!viewer?.id) throw new HttpError(401, "AniList authentication failed.");
    if (typeof input.account !== "string" || viewer.name.toLowerCase() !== input.account.toLowerCase())
      throw new HttpError(409, "The AniList token belongs to another account. Reconnect the selected account.");
    const occupied = await env.DB.prepare("SELECT credential_hash FROM accounts WHERE id=?").bind(viewer.id).first();
    if (occupied?.credential_hash) throw new HttpError(426, "Update AniPresence to 3.1.1 or newer to connect this account.");
    await env.DB.prepare(`INSERT INTO accounts(id,username,token) VALUES(?,?,?)
      ON CONFLICT(id) DO UPDATE SET username=excluded.username,token=excluded.token`).bind(viewer.id, viewer.name, await encrypt(token, env)).run();
    const library = await withAccountLock(env, viewer, fresh => refreshLibrary(env, fresh, token));
    return json({ token: await session(env, viewer.id), account: viewer.name, library });
  }
  if (path === "/api/pair" && request.method === "POST") {
    const input = await body(request);
    if (!/^[a-f0-9]{64}$/.test(input.code || "")) throw new HttpError(400, "Invalid pairing link.");
    const pairing = await env.DB.prepare("DELETE FROM pairings WHERE hash=? AND expires>? RETURNING account_id")
      .bind(await digest(input.code), now()).first();
    if (!pairing) throw new HttpError(401, "This pairing link expired or was already used.");
    const value = await session(env, pairing.account_id);
    return json({ paired: true }, 200, { "Set-Cookie": `ap_session=${value}; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=${30 * DAY}` });
  }
  const account = await authenticate(request, env);
  if (path === "/api/continuity") {
    if (request.method === "GET") {
      const position = account.resume_until > now() && account.resume_cipher
        ? JSON.parse(await decrypt(account.resume_cipher, env)) : null;
      return json({ account: account.username, version: account.resume_version, position });
    }
    const input = await body(request, 1024);
    if (!input || !Number.isSafeInteger(input.version) || input.version < 0 ||
        Object.keys(input).some(k => !["version", "position"].includes(k)))
      throw new HttpError(400, "Invalid handoff revision.");
    const p = input.position;
    if (p !== null && (!p || Object.keys(p).some(k => !["media", "unit", "timestamp", "duration"].includes(k)) ||
        typeof p.media !== "string" || !/^anilist:ANIME:[1-9]\d{0,9}$/.test(p.media) ||
        Number(p.media.split(":")[2]) >= 2147483648 || typeof p.unit !== "string" ||
        !/^(?:\d{1,8}(?:\.\d{1,6})?|(?:OVA|OAD|SP|Special|Extra)(?:[. -]?\d{1,4})?)$/i.test(p.unit) ||
        !Number.isFinite(p.timestamp) || !Number.isFinite(p.duration) ||
        p.timestamp < 0 || p.timestamp >= p.duration || p.duration > 86400))
      throw new HttpError(400, "Invalid anime handoff.");
    const cipher = p === null ? "" : await encrypt(JSON.stringify(p), env);
    const row = await env.DB.prepare(`UPDATE accounts SET resume_cipher=?,resume_until=?,
      resume_version=resume_version+1 WHERE id=? AND resume_version=? RETURNING resume_version`)
      .bind(cipher, p === null ? 0 : now()+7*DAY, account.id, input.version).first();
    if (!row) throw new HttpError(409, "A newer handoff is available. Load it before replacing it.");
    return json({ account: account.username, version: row.resume_version, position: p });
  }
  if (path === "/api/credentials" && request.method === "GET") {
    return json({ token: await decrypt(account.token, env), account: account.username, user_id: account.anilist_id || account.id });
  }
  if (path === "/api/sync/begin" && request.method === "POST") {
    const lease = random();
    const locked = await env.DB.prepare("UPDATE accounts SET sync_lease=?,sync_until=? WHERE id=? AND sync_until<? RETURNING id")
      .bind(lease, now() + 90, account.id, now()).first();
    if (!locked) throw new HttpError(409, "Another device is syncing this account. Retry shortly.");
    return json({ lease });
  }
  if (path === "/api/sync/release" && request.method === "POST") {
    const input = await body(request);
    if (typeof input.lease !== "string") throw new HttpError(400, "Missing sync lease.");
    await env.DB.prepare("UPDATE accounts SET sync_lease='',sync_until=0 WHERE id=? AND sync_lease=?").bind(account.id, input.lease).run();
    return json({ released: true });
  }
  if (path === "/api/sync/check" && request.method === "POST") {
    const input = await body(request,256);
    if (!input?.lease || input.lease!==account.sync_lease || account.sync_until<=now())
      throw new HttpError(409,"Sync expired. Refresh before saving.");
    return json({ok:true});
  }
  if (path === "/api/library" && request.method === "POST") {
    const input = await body(request, 8 * 1024 * 1024);
    if (typeof input.lease !== "string" || !Array.isArray(input.library) || input.library.length > 10000)
      throw new HttpError(400, "Invalid library snapshot.");
    const library = input.library.map(cleanEntry);
    const updated = await env.DB.prepare(`UPDATE accounts SET library=?,synced_at=?,sync_lease='',sync_until=0
      WHERE id=? AND sync_lease=? AND sync_until>? RETURNING id`)
      .bind(JSON.stringify(library), now(), account.id, input.lease, now()).first();
    if (!updated) throw new HttpError(409, "The sync expired. Refresh before trying again.");
    return json({ synced_at: now() });
  }
  if (path === "/api/state" && request.method === "GET") {
    return json({ account: account.username, user_id:account.anilist_id || account.id, library: JSON.parse(account.library), preferences: JSON.parse(account.preferences),
      version: account.version, synced_at: account.synced_at, transport: "client-direct" });
  }
  if (path === "/api/pairing" && request.method === "POST") {
    const code = random();
    await env.DB.batch([
      env.DB.prepare("DELETE FROM pairings WHERE account_id=? OR expires<?").bind(account.id, now()),
      env.DB.prepare("DELETE FROM sessions WHERE expires<?").bind(now()),
      env.DB.prepare("INSERT INTO pairings(hash,account_id,expires) VALUES(?,?,?)").bind(await digest(code), account.id, now() + 600)
    ]);
    return json({ url: `${url.origin}/#pair=${code}`, expires: now() + 600 });
  }
  if (path === "/api/logout" && request.method === "POST") {
    await env.DB.prepare("DELETE FROM sessions WHERE hash=?").bind(account.sessionHash).run();
    return json({ signed_out: true }, 200, { "Set-Cookie": "ap_session=; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=0" });
  }
  if (path === "/api/revoke" && request.method === "POST") {
    await env.DB.batch([env.DB.prepare("DELETE FROM sessions WHERE account_id=?").bind(account.id),
      env.DB.prepare("DELETE FROM pairings WHERE account_id=?").bind(account.id),
      env.DB.prepare("DELETE FROM accounts WHERE id=?").bind(account.id)]);
    return json({ revoked: true });
  }
  if (path === "/api/preferences" && request.method === "POST") {
    const input = await body(request), clean = preferences(input.preferences);
    if (!Number.isSafeInteger(input.version) || input.version < 0) throw new HttpError(400, "Invalid preference revision.");
    const row = await env.DB.prepare("UPDATE accounts SET preferences=?,version=version+1 WHERE id=? AND version=? RETURNING version")
      .bind(JSON.stringify(clean), account.id, Number(input.version)).first();
    if (!row) throw new HttpError(409, "Preferences changed on another device. Refresh and try again.");
    return json({ preferences: clean, version: row.version });
  }
  if (path === "/api/refresh" && request.method === "POST") {
    return withAccountLock(env, account, async fresh => {
      if (now() - fresh.synced_at < 60) return json({ library: JSON.parse(fresh.library), synced_at: fresh.synced_at });
      return json({ library: await refreshLibrary(env, fresh, await decrypt(fresh.token, env)), synced_at: now() });
    });
  }
  if (path === "/api/progress" && request.method === "POST") {
    const input = await body(request);
    if (!Number.isSafeInteger(input.id) || input.id <= 0 || !Number.isSafeInteger(input.progress) || input.progress < 0 ||
        input.progress > 10000 || !Number.isSafeInteger(input.expected)) throw new HttpError(400, "Invalid episode progress.");
    return withAccountLock(env, account, async fresh => {
    const token = await decrypt(fresh.token, env);
    const data = await anilist(`query ($id:Int) { Media(id:$id,type:ANIME) { episodes mediaListEntry { progress status } } }`, { id: input.id }, token);
    if (!data.Media) throw new HttpError(404, "Anime not found.");
    const previous = data.Media.mediaListEntry || { progress: 0, status: "CURRENT" };
    if (previous.progress !== input.expected) throw new HttpError(409, "AniList progress changed. Refresh your library first.");
    if (data.Media.episodes && input.progress > data.Media.episodes) throw new HttpError(400, "Progress exceeds the episode count.");
    const status = input.progress === previous.progress ? previous.status :
      data.Media.episodes && input.progress === data.Media.episodes ? "COMPLETED" :
        previous.status === "REPEATING" ? "REPEATING" : "CURRENT";
    const result = await anilist(`mutation ($id:Int,$progress:Int,$status:MediaListStatus) {
      SaveMediaListEntry(mediaId:$id,progress:$progress,status:$status) { progress status }
    }`, { id: input.id, progress: input.progress, status }, token);
    if (result.SaveMediaListEntry?.progress !== input.progress) throw new HttpError(502, "AniList did not confirm the update.");
    // Apply the confirmed mutation locally before any optional full refresh.
    const library = JSON.parse(fresh.library);
    const entry = library.find(e => e.anilist_id === input.id);
    if (entry) Object.assign(entry, result.SaveMediaListEntry);
    await env.DB.prepare("UPDATE accounts SET library=?,synced_at=0 WHERE id=?").bind(JSON.stringify(library), account.id).run();
    return json({ ...result.SaveMediaListEntry, previous });
    });
  }
  if (path === "/api/discover" && request.method === "GET") {
    const season = ["WINTER", "SPRING", "SUMMER", "FALL"].includes(url.searchParams.get("season")) ? url.searchParams.get("season") : ["WINTER", "SPRING", "SUMMER", "FALL"][Math.floor(new Date().getMonth() / 3)];
    const year = Math.trunc(Math.max(1990, Math.min(new Date().getFullYear() + 1, Number(url.searchParams.get("year")) || new Date().getFullYear())));
    const page = Math.trunc(Math.max(1, Math.min(20, Number(url.searchParams.get("page")) || 1)));
    const data = await seasonCatalogue(season, year, page);
    let entries = (data.Page?.media || []).map(mediaEntry);
    if (url.searchParams.get("mode") === "personal") entries = rank(entries, JSON.parse(account.library), JSON.parse(account.preferences));
    return json({ entries, hasNextPage: !!data.Page?.pageInfo?.hasNextPage, season, year });
  }
  throw new HttpError(404, "Not found.");
}
export default {
  async fetch(request, env) {
    try {
      const result = await route(request, env);
      const response = new Response(result.body, result);
      response.headers.set("X-Content-Type-Options", "nosniff");
      response.headers.set("Referrer-Policy", "no-referrer");
      response.headers.set("X-Frame-Options", "DENY");
      response.headers.set("Content-Security-Policy", "default-src 'self'; img-src 'self' https: data:; style-src 'self'; script-src 'self'; connect-src 'self' https://graphql.anilist.co; object-src 'none'; base-uri 'none'; frame-ancestors 'none'");
      return response;
    } catch (error) {
      return json({error:error instanceof HttpError ? error.message : "The companion could not complete this request. Please retry."},
        error instanceof HttpError ? error.status : 500, {"Referrer-Policy":"no-referrer"});
    }
  }
};

function cleanEntry(entry) {
  if (!entry || !Number.isSafeInteger(entry.anilist_id) || entry.anilist_id <= 0 ||
      (entry.media_type !== undefined && entry.media_type !== "ANIME") ||
      (entry.type !== undefined && entry.type !== "ANIME") ||
      (entry.media_key !== undefined && entry.media_key !== `anilist:ANIME:${entry.anilist_id}`))
    throw new HttpError(400, "Invalid anime in library.");
  const result = { anilist_id: entry.anilist_id, media_type: "ANIME" };
  for (const key of ["title", "format", "status", "media_status"])
    result[key] = typeof entry[key] === "string" ? entry[key].slice(0, 500) : "";
  for (const key of ["cover", "banner_url", "trailer_url"])
    result[key] = typeof entry[key] === "string" && /^https:\/\//.test(entry[key]) ? entry[key].slice(0, 2000) : "";
  for (const key of ["episodes", "progress", "score", "updated", "mean_score", "season_year", "airing_at", "next_episode"])
    result[key] = Number.isFinite(entry[key]) && entry[key] >= 0 ? entry[key] : null;
  for (const key of ["genres", "studios"])
    result[key] = (Array.isArray(entry[key]) ? entry[key] : []).filter(v => typeof v === "string").slice(0, 30).map(v => v.slice(0, 100));
  return result;
}
