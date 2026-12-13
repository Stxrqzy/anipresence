// Direct accounts are device scoped. No browser endpoint returns the OAuth token.
import { httpsOrigin, perform } from "../backend/provider.mjs";
const DAY = 86400;
const now = () => Math.floor(Date.now()/1000);
const cookie = (request, name) => request.headers.get("Cookie")?.split(/;\s*/)
  .find(v => v.startsWith(name+"="))?.slice(name.length+1) || "";
const session = "__Host-ap_device";
const challenge = "__Host-ap_oauth";
const setCookie = (name, value, age) =>
  `${name}=${value}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age=${age}`;
const redirect = (location, cookies=[]) => {
  const headers = new Headers({Location:location, "Cache-Control":"no-store", "Referrer-Policy":"no-referrer"});
  for (const c of cookies) headers.append("Set-Cookie",c);
  return new Response(null,{status:303,headers});
};
const statuses = ["CURRENT","COMPLETED","PLANNING","PAUSED","DROPPED","REPEATING"];

export function configured(env) {
  if (!/^\d+$/.test(env.ANILIST_CLIENT_ID || "") || !(env.TOKEN_KEY?.length >= 32)) return false;
  if (!env.ANILIST_BACKEND_ORIGIN && !env.ANILIST_BACKEND_KEY) return !!env.ANILIST_CLIENT_SECRET;
  return httpsOrigin(env.ANILIST_BACKEND_ORIGIN) && env.ANILIST_BACKEND_ORIGIN !== env.COMPANION_ORIGIN &&
    /^[a-f0-9]{64}$/.test(env.ANILIST_BACKEND_KEY || "");
}

async function provider(env, input) {
  // Never retry an exchange or a mutation on a different transport.
  if (!configured(env)) throw new Error();
  if (!env.ANILIST_BACKEND_ORIGIN) return perform(env,input);
  const res = await fetch(env.ANILIST_BACKEND_ORIGIN+"/v1/anilist", {
    method:"POST",redirect:"manual",signal:AbortSignal.timeout(25000),
    headers:{"Content-Type":"application/json",Authorization:`Bearer ${env.ANILIST_BACKEND_KEY}`},
    body:JSON.stringify({...input,client:env.ANILIST_CLIENT_ID,origin:env.COMPANION_ORIGIN})
  });
  if (res.status !== 200) throw new Error();
  return res.json();
}

export async function cloud(request, env, tools) {
  const {digest, encrypt, decrypt, random, json, body, HttpError, preferences, mediaEntry} = tools;
  const url = new URL(request.url);
  const path = url.pathname.slice("/api/cloud/".length);
  const post = request.method === "POST";
  const db = (sql,...args) => env.DB.prepare(sql).bind(...args);
  const fail = (status,message) => { throw new HttpError(status,message); };
  const anilist = async (operation,variables,token) => {
    let result;
    try { result = await provider(env,{operation,variables,token}); }
    catch { fail(502,"The Companion could not contact AniList. Sync before retrying."); }
    if (result?.status===401) fail(401,"Reconnect your AniList account.");
    if (result?.status===429) fail(503,"AniList rate limit reached. Try again shortly.");
    if (result?.status!==200 || !result.data) fail(502,"AniList request failed. Sync before retrying.");
    return result.data;
  };
  if (path==="accounts" && !post && !cookie(request,session)) fail(401,"Sign in with AniList.");
  if (url.protocol !== "https:" || url.origin !== env.COMPANION_ORIGIN)
    fail(503,"Companion sign-in needs its configured HTTPS origin.");
  if (post && request.headers.get("Origin") !== url.origin) fail(403,"Same-origin requests only.");
  const deviceHash = await digest(cookie(request,session));
  const device = await db("SELECT * FROM web_devices WHERE hash=? AND expires>?",deviceHash,now()).first();
  const callback = url.origin+"/api/cloud/callback";
  if (path==="login" && post) {
    await body(request,256);
    if (!configured(env))
      fail(503,"The host has not enabled AniList login yet.");
    const state = random(), nonce = random();
    await env.DB.batch([
      db("DELETE FROM oauth_states WHERE expires<=?",now()),
      db("DELETE FROM web_devices WHERE expires<=?",now()),
      db("INSERT INTO oauth_states VALUES(?,?,?)",await digest(state+nonce),deviceHash,now()+600)
    ]);
    const params = new URLSearchParams({client_id:env.ANILIST_CLIENT_ID, redirect_uri:callback,
      response_type:"code", state});
    return json({url:`https://anilist.co/api/v2/oauth/authorize?${params}`},200,
      {"Set-Cookie":setCookie(challenge,nonce,600)});
  }
  if (path==="callback" && !post) {
    const state = url.searchParams.get("state"), nonce = cookie(request,challenge);
    const clear = setCookie(challenge,"",0);
    if (!/^[a-f0-9]{64}$/.test(state) || !nonce || url.searchParams.getAll("state").length !== 1 ||
        !await db("DELETE FROM oauth_states WHERE hash=? AND device_hash=? AND expires>? RETURNING hash",
          await digest(state+nonce),deviceHash,now()).first()) return redirect("/?auth=invalid");
    const code = url.searchParams.get("code");
    if (url.searchParams.has("error") || !code || code.length>4096 || url.searchParams.getAll("code").length!==1)
      return redirect("/?auth=denied",[clear]);
    let failure = "token";
    try {
      const response = await provider(env,{operation:"exchange",code});
      if (response.status!==200) {
        if ([400,401].includes(response.status)) failure = "exchange";
        if (response.status===429) failure = "limited";
        throw new Error();
      }
      const grant = response.data;
      const token = grant.access_token;
      if (typeof token!=="string" || !token || !(Number(grant.expires_in)>0)) throw new Error();
      failure = "viewer";
      const {Viewer:user} = await anilist("viewer",{},token);
      if (!Number.isSafeInteger(user?.id) || user.id<=0 || !user.name) throw new Error();
      failure = "session";
      const id = device?.id || random(), secret = random(), hash = await digest(secret);
      const expiry = now()+30*DAY;
      const rotate = device
        ? db("UPDATE web_devices SET hash=?,active=?,expires=?,revision=? WHERE id=? AND hash=? AND revision=?",
          hash,user.id,expiry,random(),id,deviceHash,device.revision)
        : db("INSERT INTO web_devices(id,hash,active,expires,revision) VALUES(?,?,?,?,?)",
          id,hash,user.id,expiry,random());
      await env.DB.batch([rotate, db(`INSERT INTO web_profiles(device,uid,username,avatar,token,expires)
        SELECT id,?,?,?,?,? FROM web_devices WHERE hash=?
        ON CONFLICT(device,uid) DO UPDATE SET username=excluded.username,avatar=excluded.avatar,
          token=excluded.token,expires=excluded.expires`,user.id,user.name,user.avatar?.medium || "",
        await encrypt(token,env),Math.min(expiry,now()+Number(grant.expires_in)),hash)]);
      if (!await db("SELECT id FROM web_devices WHERE hash=?",hash).first()) throw new Error();
      return redirect("/",[clear,setCookie(session,secret,30*DAY)]);
    } catch (error) {
      if (failure==="viewer" && error instanceof HttpError && error.status===503) failure="limited";
      // Only fixed status codes leave this route. Never expose provider responses or grant details.
      return redirect("/?auth="+failure,[clear]);
    }
  }
  if (!device) fail(401,"Sign in with AniList.");
  if (path==="accounts" && !post) {
    const rows = await db(`SELECT uid,username,avatar,expires>? AS connected,linked IS NOT NULL AS linked
      FROM web_profiles WHERE device=? ORDER BY username`,now(),device.id).all();
    return json({accounts:rows.results,active:device.active,revision:device.revision});
  }
  if (request.headers.get("X-AP-Profile") !== `${device.active}:${device.revision}`)
    fail(409,"Account changed. Reload this tab.");
  const input = post ? await body(request) : {};
  const uid = device.active;
  const scope = [device.id,uid];
  const current = async () => {
    if (!await db("SELECT id FROM web_devices WHERE id=? AND active=? AND revision=? AND expires>?",
        ...scope,device.revision,now()).first()) fail(409,"Account changed. Reload this tab.");
  };
  const changed = result => {
    if (!(result.meta?.changes ?? result.changes)) fail(409,"Account changed. Reload this tab.");
  };
  // Don't let a matching legacy cookie silently log a removed account back in.
  const revokePaired = async target => db(`DELETE FROM sessions WHERE hash=?
    AND (?=0 OR account_id IN (SELECT id FROM accounts WHERE anilist_id=?))
    AND EXISTS(SELECT 1 FROM web_devices WHERE id=? AND revision=?)`,
    await digest(cookie(request,"ap_session")),target,target,device.id,device.revision);
  if (path==="logout-all" && post) {
    const result = await env.DB.batch([await revokePaired(0),
      db("DELETE FROM web_devices WHERE id=? AND revision=?",device.id,device.revision)]);
    changed(result[1]);
    return json({ok:true},200,{"Set-Cookie":setCookie(session,"",0)});
  }
  if ((path==="switch" || path==="remove") && post) {
    const target = input.id;
    if (!Number.isSafeInteger(target) || !await db("SELECT uid FROM web_profiles WHERE device=? AND uid=?",
        device.id,target).first()) fail(404,"Account not found.");
    const next = path==="switch" ? target : uid!==target ? uid :
      (await db("SELECT uid FROM web_profiles WHERE device=? AND uid<>? ORDER BY expires DESC LIMIT 1",
        device.id,target).first())?.uid;
    const changes = [];
    if (path==="remove") changes.push(await revokePaired(target));
    if (!next) {
      changes.push(db("DELETE FROM web_devices WHERE id=? AND revision=?",device.id,device.revision));
      changed((await env.DB.batch(changes)).at(-1));
      return json({ok:true},200,{"Set-Cookie":setCookie(session,"",0)});
    }
    if (path==="remove") changes.push(db(`DELETE FROM web_profiles WHERE device=? AND uid=?
      AND EXISTS(SELECT 1 FROM web_devices WHERE id=? AND revision=?)`,device.id,target,device.id,device.revision));
    changes.push(db("UPDATE web_devices SET active=?,revision=? WHERE id=? AND revision=?",
      next,random(),device.id,device.revision));
    changed((await env.DB.batch(changes)).at(-1));
    return json({ok:true});
  }
  const profile = await db("SELECT * FROM web_profiles WHERE device=? AND uid=?",...scope).first();
  if (!profile || profile.expires<=now()) fail(401,"Reconnect this AniList account.");
  const token = await decrypt(profile.token,env);
  const query = async (doc,variables={}) => {
    try { return await anilist(doc,variables,token); }
    catch (error) {
      if (error.status===401) {
        await db("UPDATE web_profiles SET expires=0,token='' WHERE device=? AND uid=? AND token=?",
          ...scope,profile.token).run();
        fail(401,"Authorization expired. Reconnect this account.");
      }
      throw error;
    }
  };
  const verify = user => {
    if (user?.id !== uid) fail(403,"Account verification failed.");
    return user;
  };
  if (path==="state" && !post) {
    const data = await query("library",{id:uid});
    const viewer = verify(data.Viewer);
    await current();
    if (!data.MediaListCollection?.lists) fail(502,"AniList library unavailable.");
    const entries = new Map();
    for (const group of data.MediaListCollection.lists) for (const row of group.entries || []) {
      if (row.media) entries.set(row.media.id,{...mediaEntry(row.media),progress:row.progress,
        status:row.status,score:row.score,updated:row.updatedAt});
    }
    return json({account:viewer.name,uid,avatar:viewer.avatar?.medium,stats:viewer.statistics?.anime,
      library:[...entries.values()],synced_at:now(),version:profile.version,linked:!!profile.linked,
      preferences:JSON.parse(profile.preferences),transport:"oauth"});
  }
  if (path==="preferences" && post) {
    const prefs = preferences(input.preferences);
    const row = await db(`UPDATE web_profiles SET preferences=?,version=version+1
      WHERE device=? AND uid=? AND version=? AND EXISTS(SELECT 1 FROM web_devices WHERE id=? AND revision=?)
      RETURNING version`,JSON.stringify(prefs),...scope,input.version,device.id,device.revision).first();
    if (!row) fail(409,"Preferences changed. Refresh first.");
    return json({preferences:prefs,version:row.version});
  }
  if (path==="entry" && post) {
    if (!Number.isSafeInteger(input.id) || input.id<=0 || !statuses.includes(input.status) ||
        !Number.isInteger(input.progress) || input.progress<0 || input.progress>10000 ||
        !Number.isInteger(input.score) || input.score<0 || input.score>100)
      fail(400,"Check status, progress and rating.");
    const lease = random();
    if (!await db(`UPDATE web_profiles SET lease=?,until_at=? WHERE device=? AND uid=?
        AND until_at<? RETURNING uid`,lease,now()+60,...scope,now()).first()) fail(409,"Update in progress.");
    try {
      const remote = await query("entry",{id:input.id});
      verify(remote.Viewer);
      const old = remote.Media?.mediaListEntry;
      if (!remote.Media || (remote.Media.episodes && input.progress>remote.Media.episodes))
        fail(400,"Check the episode count.");
      if ((old?.updatedAt ?? null)!==input.expected || (old &&
          (old.status!==input.was?.status || old.progress!==input.was?.progress || old.score!==input.was?.score)))
        fail(409,"This entry changed on AniList. Sync before editing.");
      await current();
      const vars = {id:input.id,status:input.status,progress:input.progress};
      if (old?.score !== input.score) vars.score = input.score;
      const {SaveMediaListEntry:saved} = await query("save",vars);
      if (saved?.userId!==uid || saved.mediaId!==input.id || saved.progress!==input.progress || saved.status!==input.status)
        fail(502,"Update not confirmed. Sync before retrying.");
      return json({progress:saved.progress,status:saved.status,score:saved.score,updated:saved.updatedAt});
    } finally {
      await db("UPDATE web_profiles SET lease='',until_at=0 WHERE device=? AND uid=? AND lease=?",...scope,lease).run();
    }
  }
  if (path==="link" && post) {
    if (input.confirm !== true) fail(400,"Confirm desktop linking.");
    verify((await query("viewer")).Viewer);
    let paired;
    if (input.code) {
      if (!/^[0-9a-f]{64}$/.test(input.code)) fail(400,"Invalid link.");
      paired = await db(`SELECT a.* FROM accounts a JOIN pairings p ON p.account_id=a.id
        WHERE p.hash=? AND p.expires>?`,await digest(input.code),now()).first();
    } else {
      paired = await db(`SELECT a.* FROM accounts a JOIN sessions s ON s.account_id=a.id
        WHERE s.hash=? AND s.expires>?`,await digest(cookie(request,"ap_session")),now()).first();
    }
    if (!paired || paired.anilist_id!==uid) fail(403,"Use a pairing link from this same AniList account.");
    verify((await anilist("viewer",{},await decrypt(paired.token,env))).Viewer);
    await current();
    if (input.code && !await db("DELETE FROM pairings WHERE hash=? AND expires>? RETURNING account_id",
        await digest(input.code),now()).first()) fail(409,"Pairing link expired or used.");
    await db(`UPDATE web_profiles SET linked=?,preferences=CASE WHEN version=0 THEN ? ELSE preferences END,
      version=version+1 WHERE device=? AND uid=?`,paired.id,paired.preferences,...scope).run();
    return json({linked:true});
  }
  if (path==="unlink" && post) {
    await current();
    await db("UPDATE web_profiles SET linked=NULL WHERE device=? AND uid=?",...scope).run();
    return json({linked:false});
  }
  if (path==="continuity" && profile.linked) {
    const row = await db("SELECT * FROM accounts WHERE id=? AND anilist_id=?",profile.linked,uid).first();
    if (!row) fail(404,"Desktop unlinked.");
    await current();
    if (post) {
      if (input.position!==null || !Number.isSafeInteger(input.version)) fail(400,"Expected clear position.");
      if (!await db(`UPDATE accounts SET resume_cipher='',resume_until=0,resume_version=resume_version+1
          WHERE id=? AND resume_version=? RETURNING id`,row.id,input.version).first()) fail(409,"Reload the shared position.");
      return json({position:null});
    }
    return json({account:profile.username,version:row.resume_version,position:row.resume_until>now() &&
      row.resume_cipher ? JSON.parse(await decrypt(row.resume_cipher,env)) : null});
  }
  fail(404,"Unknown Companion action.");
}
