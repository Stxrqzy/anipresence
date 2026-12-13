import test from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
import worker, { digest, preferences, rank } from "../src/worker.js";
import { createAniList } from "../public/anilist.js";

function database() {
  const db = new DatabaseSync(":memory:");
  db.exec("PRAGMA foreign_keys=ON");
  for (const file of ["0001_accounts.sql", "0002_sync_lease.sql", "0003_direct_clients.sql", "0004_continuity.sql","0005_oauth.sql"])
    db.exec(readFileSync(new URL(`../migrations/${file}`, import.meta.url), "utf8"));
  return {
    prepare(sql) {
      const stmt = db.prepare(sql); let values = [];
      return {
        bind(...args) { values = args; return this; },
        async first() { return stmt.get(...values) || null; },
        async all() { return {results:stmt.all(...values)}; },
        async run() { return stmt.run(...values); }
      };
    },
    async batch(statements) {
      db.exec("BEGIN");
      try { const results = await Promise.all(statements.map(s => s.run())); db.exec("COMMIT"); return results; }
      catch (error) { db.exec("ROLLBACK"); throw error; }
    },
    close() { db.close(); }
  };
}

function oauth(t) {
  const origin="https://companion.example";
  const env={COMPANION_ORIGIN:origin,ENABLE_WEB_OAUTH:"true",DB:database(),TOKEN_KEY:"local-unit-test-credential-only-32chars",
    ANILIST_CLIENT_ID:"123",ANILIST_CLIENT_SECRET:"only-for-unit-tests"};
  t.after(()=>env.DB.close());
  const cfg={cookies:{},profile:"",mutations:[],revoke:false,env};
  t.mock.method(globalThis,"fetch",async (url,init)=>{
    const payload=JSON.parse(init.body);
    if(url==="https://anilist.co/api/v2/oauth/token"){
      if(cfg.exchangeError)return new Response("",{status:400});
      assert.equal(payload.client_secret,env.ANILIST_CLIENT_SECRET);
      assert.equal(payload.redirect_uri,origin+"/api/cloud/callback");
      return Response.json({access_token:"only-unit-tests-"+payload.code,expires_in:3600});
    }
    assert.equal(url,"https://graphql.anilist.co");
    if(cfg.revoke)return new Response("",{status:401});
    const id=init.headers.Authorization.endsWith("alice")?1:2;
    const user={id,name:id===1?"Alice":"Bob",avatar:{medium:"https://example.org/image.png"}};
    const data={Viewer:user};
    const row={status:"CURRENT",progress:id,score:80,updatedAt:12};
    if(payload.query.includes("MediaListCollection")){
      assert.equal(payload.variables.id,id);
      data.MediaListCollection={lists:[{entries:[{...row,media:{id:7,title:{english:"Series"}}}]}]};
    }
    if(payload.query.includes("mediaListEntry")){
      if(cfg.duringRead)await cfg.duringRead();
      data.Media={episodes:12,mediaListEntry:row};
    }
    if(payload.query.includes("SaveMediaListEntry")){
      cfg.mutations.push(id);
      data.SaveMediaListEntry={userId:id,mediaId:7,...payload.variables,updatedAt:13};
    }
    return Response.json({data});
  });
  cfg.request=async(path,body,headers={})=>{
    const res=await worker.fetch(new Request(origin+"/api/"+path,{method:body?"POST":"GET",
      headers:{"Content-Type":"application/json",Origin:origin,"X-AP-Profile":cfg.profile,
        Cookie:Object.entries(cfg.cookies).map(([k,v])=>k+"="+v).join("; "),...headers},
      body:body?JSON.stringify(body):undefined}),env);
    for(const line of res.headers.getSetCookie()){
      assert.match(line,/HttpOnly/);assert.match(line,/Secure/);
      const [key,value]=line.split(";")[0].split("=");cfg.cookies[key]=value;
    }
    assert.doesNotMatch(await res.clone().text(),/only-unit-tests-|only-for-unit-tests/);
    return res;
  };
  cfg.begin=async()=>{
    const {url}=await (await cfg.request("cloud/login",{})).json();
    assert.equal(new URL(url).origin,"https://anilist.co");
    return new URL(url).searchParams.get("state");
  };
  cfg.profiles=async()=>{
    const result=await (await cfg.request("cloud/accounts")).json();
    cfg.profile=`${result.active}:${result.revision}`;
    return result;
  };
  cfg.login=async name=>{
    const state=await cfg.begin();
    const res=await cfg.request(`cloud/callback?state=${state}&code=${name}`);
    assert.equal(res.headers.get("location"),"/");
    return cfg.profiles();
  };
  return cfg;
}

test("incomplete or unsafe server configurations fail closed even with a direct client secret",async t=>{
  const h=oauth(t);
  h.env.ANILIST_BACKEND_KEY="ab".repeat(32);
  for(const host of [undefined,h.env.COMPANION_ORIGIN,"http://backend.example","https://name@backend.example","https://backend.example/path"]){
    h.env.ANILIST_BACKEND_ORIGIN=host;
    assert.equal((await h.request("cloud/login",{})).status,503);
    assert.equal((await (await h.request("health")).json()).oauth,false);
  }
});

test("OAuth rejects CSRF, mismatched browsers, invalid and replayed state, denial and untrusted redirects",async t=>{
  const h=oauth(t);
  assert.equal((await h.request("cloud/login",{},{Origin:"https://other.example"})).status,403);
  const state=await h.begin();
  const callback=`cloud/callback?state=${state}&code=alice`;
  assert.match((await h.request(callback,null,{Cookie:""})).headers.get("location"),/invalid/);
  assert.match((await h.request(`cloud/callback?state=${state}&error=denied`)).headers.get("location"),/denied/);
  assert.match((await h.request(callback)).headers.get("location"),/invalid/);
  assert.equal((await h.request("cloud/accounts")).status,401);
  const expired=await h.begin();
  await h.env.DB.prepare("UPDATE oauth_states SET expires=0").run();
  assert.match((await h.request(`cloud/callback?state=${expired}&code=alice`)).headers.get("location"),/invalid/);
  h.exchangeError=true;
  const bad=await h.begin();
  assert.match((await h.request(`cloud/callback?state=${bad}&code=bob`)).headers.get("location"),/exchange/);
  assert.equal((await h.request("cloud/accounts")).status,401);
  h.env.COMPANION_ORIGIN="https://other.example";
  assert.equal((await h.request("cloud/login",{})).status,503);
});

test("OAuth rechecks profiles after remote reads, encrypts tokens and discards expired sessions",async t=>{
  const h=oauth(t);
  await h.login("alice");await h.login("bob");
  const stored=await h.env.DB.prepare("SELECT token FROM web_profiles WHERE uid=2").first();
  assert.doesNotMatch(stored.token,/only-unit-tests/);
  const snapshot=await (await h.request("cloud/state")).json();
  h.duringRead=()=>h.request("cloud/switch",{id:1});
  assert.equal((await h.request("cloud/entry",{id:7,status:"CURRENT",progress:3,score:80,
    was:snapshot.library[0],expected:12})).status,409);
  assert.deepEqual(h.mutations,[]);
  await h.profiles();
  await h.env.DB.prepare("UPDATE web_profiles SET expires=0 WHERE uid=1").run();
  assert.equal((await h.request("cloud/state")).status,401);
  assert.equal((await h.request("cloud/switch",{id:2})).status,200);
  await h.profiles();
  assert.equal((await h.request("cloud/state")).status,200);
  await h.env.DB.prepare("UPDATE web_devices SET expires=0").run();
  assert.equal((await h.request("cloud/accounts")).status,401);
});

test("existing pairing requires independent ownership proof; removing OAuth cannot reopen that paired session",async t=>{
  const h=oauth(t);
  async function pair(token){
    const desktop=await (await h.request("connect",{transport:"client-direct",token,account:"Alice",user_id:1})).json();
    const pairing=await (await h.request("pairing",{},{Authorization:"Bearer "+desktop.token})).json();
    assert.equal((await h.request("pair",{code:new URL(pairing.url).hash.slice(6)})).status,200);
  }
  await pair("only-unit-tests-bob");
  await h.login("alice");
  assert.equal((await h.request("cloud/link",{confirm:true})).status,403);
  await pair("only-unit-tests-alice");
  assert.equal((await h.request("cloud/link",{confirm:true})).status,200);
  assert.equal((await h.request("cloud/remove",{id:1})).status,200);
  assert.equal((await h.request("state")).status,401);
  assert.equal((await h.request("cloud/accounts")).status,401);
});

test("standalone accounts rotate cookies, isolate writes and preferences, reject stale tabs and support logout",async t=>{
  const h=oauth(t);
  await h.login("alice");
  const original=h.cookies["__Host-ap_device"];
  assert.equal((await h.login("alice")).accounts.length,1);
  assert.notEqual(h.cookies["__Host-ap_device"],original);
  assert.equal((await h.request("credentials")).status,401);
  assert.equal((await h.request("cloud/preferences",{preferences:{theme:"oled"},version:0})).status,200);
  const previous=h.profile;
  assert.equal((await h.login("bob")).accounts.length,2);
  assert.equal((await h.request("cloud/switch",{id:404})).status,404);
  const state=await (await h.request("cloud/state")).json();
  assert.equal(state.uid,2);assert.deepEqual(state.preferences,{});
  const patch={id:7,progress:4,status:"PAUSED",score:75,expected:12,was:state.library[0]};
  assert.equal((await h.request("cloud/entry",patch,{"X-AP-Profile":previous})).status,409);
  assert.equal((await h.request("cloud/entry",{...patch,expected:13})).status,409);
  assert.equal((await h.request("cloud/entry",patch)).status,200);
  assert.deepEqual(h.mutations,[2]);
  await h.request("cloud/switch",{id:1});await h.profiles();
  assert.equal((await (await h.request("cloud/state")).json()).preferences.theme,"oled");
  await h.request("cloud/remove",{id:1});assert.equal((await h.profiles()).active,2);
  await h.request("cloud/logout-all",{});
  assert.equal((await h.request("cloud/accounts")).status,401);
});

test("revocation is per account; desktop links require consent and independent verified Viewer",async t=>{
  const h=oauth(t);
  const pair=async()=>{
    const token=(await (await h.request("connect",{transport:"client-direct",token:"only-unit-tests-alice",account:"Alice",user_id:1})).json()).token;
    return new URL((await (await h.request("pairing",{},{Authorization:"Bearer "+token})).json()).url).hash.slice(6);
  };
  const code=await pair();
  await h.login("bob");
  assert.equal((await h.request("cloud/link",{code,confirm:true})).status,403);
  await h.login("alice");
  assert.equal((await h.request("cloud/link",{code})).status,400);
  assert.equal((await h.request("cloud/link",{code,confirm:true})).status,200);
  assert.equal((await h.request("cloud/continuity")).status,200);
  await h.request("cloud/unlink",{});
  assert.equal((await h.request("cloud/continuity")).status,404);
  h.revoke=true;
  assert.equal((await h.request("cloud/state")).status,401);
  h.revoke=false;
  assert.equal((await h.request("cloud/state")).status,401);
  await h.request("cloud/switch",{id:2});await h.profiles();
  assert.equal((await h.request("cloud/state")).status,200);
});

function harness(t) {
  const env = { DB: database(), TOKEN_KEY: "test-only-secret-key-with-at-least-32-characters" };
  t.after(() => env.DB.close());
  const lists = { alpha: { progress: 3, status: "CURRENT" }, beta: { progress: 1, status: "CURRENT" } };
  const media = { id: 1, title: { english: "Example" }, episodes: 12, genres: ["Fantasy"], meanScore: 85 };
  const calls = [];
  let failMutation = false, beforeMutation = null;
  t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(url, "https://graphql.anilist.co");
    const { query, variables } = JSON.parse(init.body);
    const name = init.headers.Authorization?.includes("beta") ? "beta" : "alpha";
    calls.push({ query, variables, name });
    let data;
    if (query.includes("Viewer")) data = { Viewer: { id: name === "alpha" ? 10 : 20, name } };
    else if (query.includes("MediaListCollection")) data = { MediaListCollection: { lists: [{ entries: [{ ...lists[name], score: 90, media }] }] } };
    else if (query.includes("SaveMediaListEntry")) {
      if (beforeMutation) await beforeMutation();
      if (failMutation) return Response.json({ errors: [{ message: "private upstream details" }] });
      lists[name] = { progress: variables.progress, status: variables.status };
      data = { SaveMediaListEntry: lists[name] };
    } else if (query.includes("mediaListEntry")) data = { Media: { episodes: 12, mediaListEntry: { ...lists[name] } } };
    else data = { Page: { media: [{ ...media, id: 2 }], pageInfo: { hasNextPage: false } } };
    return Response.json({ data });
  });
  async function request(path, token, data, headers = {}) {
    return worker.fetch(new Request(`https://companion.example/api/${path}`, {
      method: data === undefined ? "GET" : "POST",
      headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(data !== undefined ? { "Content-Type": "application/json" } : {}), ...headers },
      body: data === undefined ? undefined : JSON.stringify(data)
    }), env);
  }
  async function connect(name = "alpha") {
    const response = await request("connect", "", { token: `${name}-anilist-secret`, account: name });
    assert.equal(response.status, 200); return (await response.json()).token;
  }
  return { env, request, connect, calls, lists, fail: () => failMutation = true,
    hold: callback => beforeMutation = callback };
}

test("pairing is one-time, expiring, cookie-only, and keeps account tokens encrypted", async t => {
  const h = harness(t), token = await h.connect();
  const account = await h.env.DB.prepare("SELECT * FROM accounts WHERE id=10").first();
  assert.ok(!account.token.includes("alpha-anilist-secret"));
  const response = await h.request("pairing", token, {});
  const { url } = await response.json(), code = new URLSearchParams(new URL(url).hash.slice(1)).get("pair");
  const paired = await h.request("pair", "", { code });
  assert.equal(paired.status, 200);
  const cookie = paired.headers.get("Set-Cookie");
  assert.match(cookie, /HttpOnly; Secure; SameSite=Strict/);
  assert.deepEqual(await paired.json(), { paired: true });
  const state = await h.request("state", "", undefined, { Cookie: cookie.split(";")[0] });
  assert.equal((await state.json()).account, "alpha");
  assert.equal((await h.request("pair", "", { code })).status, 401);
  const next = await (await h.request("pairing", token, {})).json();
  await h.env.DB.prepare("UPDATE pairings SET expires=0").run();
  assert.equal((await h.request("pair", "", { code: new URL(next.url).hash.slice(6) })).status, 401);
  assert.equal((await h.request("state", "f".repeat(64))).status, 401);
});

function pairedBrowser(h) {
  const jar=new Map();
  let guard;
  async function request(path,data,headers={}) {
    const res=await h.request(path,"",data,{Origin:"https://companion.example",
      Cookie:[...jar].map(([k,v])=>k+"="+v).join("; "),...(guard?{"X-AP-Profile":guard}:{}),...headers});
    for(const line of res.headers.getSetCookie()){
      assert.match(line,/HttpOnly; Secure; SameSite=Strict; Path=\//);
      const [key,value]=line.split(";")[0].split("=");
      if(value)jar.set(key,value);else jar.delete(key);
    }
    assert.equal(res.headers.get("Cache-Control"),"no-store");
    return res;
  }
  async function accounts(){
    const result=await (await request("paired/accounts")).json();
    guard=`${result.active||"none"}:${result.revision}`;
    const text=JSON.stringify(result);
    for(const value of jar.values())for(const secret of value.split("."))assert.ok(!text.includes(secret));
    assert.doesNotMatch(text,/anilist-secret|credential_hash|sessionHash/);
    return result;
  }
  async function link(token){
    return new URL((await (await h.request("pairing",token,{})).json()).url).hash.slice(6);
  }
  async function pair(token){
    await accounts();
    const code=await link(token);
    const claim=await request("paired/claim",{code});
    assert.equal(claim.status,200);
    const {ticket,user_id}=await claim.json();
    assert.equal((await request("paired/add",{ticket,user_id})).status,200);
    assert.equal(jar.has("__Host-ap_pending"),false);
    return accounts();
  }
  return {jar,request,accounts,link,pair,guard:()=>guard};
}

test("paired browsers keep legacy accounts, isolate switches and reject stale tabs even after switching back",async t=>{
  const h=harness(t),alpha=await h.connect(),beta=await h.connect("beta"),web=pairedBrowser(h);
  const calls=h.calls.length;
  assert.equal((await web.request("cloud/login",{})).status,410);
  assert.equal((await web.request("pair",{code:await web.link(alpha)})).status,200);
  const first=await web.accounts(),a=first.active;
  assert.equal(first.accounts[0].username,"alpha");
  assert.equal((await web.request("preferences",{preferences:{theme:"oled"},version:0})).status,200);
  const both=await web.pair(beta),b=both.active;
  assert.equal(web.jar.has("ap_session"),false);
  assert.deepEqual(both.accounts.map(p=>p.username),["beta","alpha"]);
  const stale={"X-AP-Profile":web.guard()};
  assert.equal((await (await web.request("state")).json()).library[0].progress,1);
  assert.equal((await web.request("paired/switch",{id:a})).status,200);
  assert.equal((await web.request("credentials")).status,409);
  assert.equal((await web.request("preferences",{preferences:{theme:"dark"},version:1})).status,409);
  assert.equal((await web.accounts()).active,a);
  const result=await (await web.request("state")).json();
  assert.equal(result.preferences.theme,"oled");
  assert.equal(result.library[0].progress,3);
  assert.equal((await web.request("paired/switch",{id:b})).status,200);
  await web.accounts();
  assert.equal((await web.request("sync/begin",{},stale)).status,409);
  assert.equal((await web.request("paired/remove",{id:a},stale)).status,409);
  assert.equal((await web.pair(alpha)).accounts.length,2);
  assert.equal((await web.request("paired/switch",{id:a})).status,404);
  assert.equal((await web.request("paired/remove",{id:b})).status,200);
  assert.equal((await web.accounts()).accounts.length,1);
  assert.equal((await web.request("paired/logout-all",{})).status,200);
  assert.equal(web.jar.size,0);
  assert.equal((await web.accounts()).active,null);
  assert.equal((await h.request("state",alpha)).status,200);
  assert.equal((await h.request("state",beta)).status,200);
  assert.equal(h.calls.length,calls);
});

test("pairing claims are one-use, browser bound, expiring and never select vaults by a supplied user ID",async t=>{
  const h=harness(t),alpha=await h.connect(),beta=await h.connect("beta");
  const web=pairedBrowser(h),other=pairedBrowser(h);
  const original=await web.pair(alpha);
  await other.accounts();
  const code=await web.link(beta);
  assert.equal((await web.request("paired/claim",{code},{Origin:"https://other.example"})).status,403);
  const {ticket,user_id}=await (await web.request("paired/claim",{code})).json();
  assert.equal((await other.request("paired/claim",{code})).status,401);
  assert.equal((await other.request("paired/add",{ticket,user_id})).status,409);
  assert.equal((await other.request("paired/switch",{id:original.active})).status,404);
  assert.equal((await web.request("paired/add",{ticket,user_id:10})).status,403);
  assert.equal((await web.accounts()).active,original.active);
  const expired=await (await web.request("paired/claim",{code:await web.link(beta)})).json();
  await h.env.DB.prepare("UPDATE pairings SET expires=0").run();
  assert.equal((await web.request("paired/add",{ticket:expired.ticket,user_id})).status,401);
  await web.pair(beta);
  const oldCookie=web.jar.get("__Host-ap_pairs");
  await h.env.DB.prepare("UPDATE sessions SET expires=0 WHERE account_id=20").run();
  assert.equal((await web.request("state")).status,409);
  assert.equal((await web.accounts()).active,original.active);
  assert.equal((await web.request("paired/logout-all",{})).status,200);
  web.jar.set("__Host-ap_pairs",oldCookie);
  assert.equal((await web.accounts()).active,null);
});

test("pairing with a replacement desktop grant renews only this browser and keeps the new vault separate",async t=>{
  const h=harness(t),web=pairedBrowser(h),second=pairedBrowser(h);
  const connect=async token=>(await (await h.request("connect","",{transport:"client-direct",token,account:"alpha",user_id:10})).json()).token;
  const old=await connect("alpha-credential-one"),fresh=await connect("alpha-credential-two");
  await web.pair(old);await second.pair(old);
  await web.request("preferences",{preferences:{theme:"light"},version:0});
  assert.equal((await web.pair(fresh)).accounts.length,1);
  assert.deepEqual((await (await web.request("state")).json()).preferences,{});
  assert.equal((await (await second.request("state")).json()).preferences.theme,"light");
  assert.equal((await web.request("revoke",{})).status,200);
  assert.equal((await web.accounts()).active,null);
  assert.equal((await second.request("credentials")).status,200);
});

test("handoff is encrypted, expiring, revisioned, account scoped and never changes AniList", async t => {
  const h = harness(t), alpha = await h.connect(), beta = await h.connect("beta");
  const calls = h.calls.length;
  const position = {media: "anilist:ANIME:1", unit: "12.50", timestamp: 48, duration: 1234};
  assert.equal((await h.request("continuity", "")).status, 401);
  for (const extra of [{url: "private"}, {unit: "file:///private"}, {timestamp: 1234}, {media: "anilist:MANGA:1"}]) {
    assert.equal((await h.request("continuity", alpha, {version: 0, position: {...position, ...extra}})).status, 400);
  }
  assert.equal((await h.request("continuity", alpha, {version: 0, position})).status, 200);
  assert.equal((await h.request("continuity", alpha, {version: 0, position: null})).status, 409);
  const cipher = (await h.env.DB.prepare("SELECT resume_cipher FROM accounts WHERE id=10").first()).resume_cipher;
  assert.ok(cipher && !cipher.includes("anilist:ANIME"));
  assert.deepEqual((await (await h.request("continuity", alpha)).json()).position, position);
  assert.equal((await (await h.request("continuity", beta)).json()).position, null);
  await h.env.DB.prepare("UPDATE accounts SET resume_until=1 WHERE id=10").run();
  assert.equal((await (await h.request("continuity", alpha)).json()).position, null);
  assert.equal((await h.request("continuity", alpha, {version: 1, position: null})).status, 200);
  assert.equal((await h.request("continuity", alpha, {version: 1, position})).status, 409);
  assert.equal(h.calls.length, calls);
});

test("preferences use optimistic revisions and remain isolated between accounts", async t => {
  const h = harness(t), alpha = await h.connect(), beta = await h.connect("beta");
  assert.equal((await h.request("preferences", alpha, { version: 0, preferences: { favorite_genres: ["Fantasy"] } })).status, 200);
  assert.equal((await h.request("preferences", alpha, { version: 0, preferences: { favorite_genres: ["Drama"] } })).status, 409);
  const state = await (await h.request("state", alpha)).json();
  assert.deepEqual(state.preferences.favorite_genres, ["Fantasy"]);
  assert.equal(state.version, 1);
  assert.deepEqual((await (await h.request("state", beta)).json()).preferences, {});
  assert.equal((await h.request("preferences", alpha, { version: "1", preferences: {} })).status, 400);
  assert.equal((await h.request("connect", "", { token: "alpha-anilist-secret", account: "beta" })).status, 409);
});

test("library snapshots reject non-anime identities before changing the account or calling AniList", async t => {
  const h = harness(t), token = await h.connect();
  const { lease } = await (await h.request("sync/begin", token, {})).json();
  const before = await h.env.DB.prepare("SELECT library,sync_lease FROM accounts WHERE id=10").first();
  const calls = h.calls.length;
  for (const fields of [{ media_type: "MANGA" }, { type: "MANGA" }, { media_key: "anilist:MANGA:1" },
                        { media_key: "anilist:ANIME:2" }]) {
    const response = await h.request("library", token, { lease, library: [
      { anilist_id: 1, title: "Anime" }, { anilist_id: 1, ...fields }] });
    assert.equal(response.status, 400);
    assert.deepEqual(await h.env.DB.prepare("SELECT library,sync_lease FROM accounts WHERE id=10").first(), before);
    assert.equal(h.calls.length, calls);
  }
  assert.equal((await h.request("library", token, { lease, library: [
    { anilist_id: 1, media_type: "ANIME", media_key: "anilist:ANIME:1", title: "Anime" }] })).status, 200);
});

test("confirmed progress supports completion/regression and rejects stale or failed changes", async t => {
  const h = harness(t), token = await h.connect();
  assert.equal((await h.request("progress", token, { id: 1, expected: 2, progress: 4 })).status, 409);
  assert.equal(h.calls.filter(c => c.query.includes("mutation")).length, 0);
  assert.equal((await h.request("progress", token, { id: 1, expected: 3, progress: 13 })).status, 400);
  const done = await h.request("progress", token, { id: 1, expected: 3, progress: 12 });
  assert.equal((await done.json()).status, "COMPLETED");
  assert.equal((await h.request("progress", token, { id: 1, expected: 12, progress: 4 })).status, 200);
  assert.equal(h.lists.alpha.status, "CURRENT");
  h.fail();
  const failed = await h.request("progress", token, { id: 1, expected: 4, progress: 5 });
  assert.equal(failed.status, 502);
  assert.ok(!(await failed.text()).includes("private upstream details"));
  assert.equal((await (await h.request("state", token)).json()).library[0].progress, 4);
});

test("concurrent device mutations are serialized and failed operations release the lease", async t => {
  const h = harness(t), token = await h.connect();
  let release, entered;
  const gate = new Promise(resolve => release = resolve), ready = new Promise(resolve => entered = resolve);
  h.hold(async () => { entered(); await gate; });
  const first = h.request("progress", token, { id: 1, expected: 3, progress: 4 });
  await ready;
  const second = await h.request("progress", token, { id: 1, expected: 3, progress: 5 });
  assert.equal(second.status, 409);
  release();
  assert.equal((await first).status, 200);
  assert.equal((await h.request("refresh", token, {})).status, 200);
});

test("origin checks, logout, and account deletion revoke access without touching other accounts", async t => {
  const h = harness(t), alpha = await h.connect(), beta = await h.connect("beta");
  assert.equal((await h.request("preferences", alpha, { version: 0, preferences: {} }, { Origin: "https://unrelated.example" })).status, 403);
  assert.equal((await h.request("logout", alpha, {})).status, 200);
  assert.equal((await h.request("state", alpha)).status, 401);
  const again = await h.connect();
  assert.equal((await h.request("revoke", again, {})).status, 200);
  assert.equal((await h.request("state", again)).status, 401);
  assert.equal((await h.request("state", beta)).status, 200);
  assert.equal(await h.env.DB.prepare("SELECT * FROM accounts WHERE id=10").first(), null);
});

test("recommendations respond to ratings, drops, feedback and exclusions", () => {
  const prefs = preferences({ favorite_genres: ["Fantasy", "Fantasy"], avoid_genres: ["Horror"],
    feedback: { "4": { vote: "hide", genres: ["Fantasy"] } }, token: "must not persist" });
  assert.equal(prefs.token, undefined);
  const entries = [1, 2, 3, 4, 5].map(id => ({ anilist_id: id, genres: [id === 3 ? "Horror" : id === 5 ? "Drama" : "Fantasy"] }));
  const result = rank(entries, [{ anilist_id: 1, score: 100, genres: ["Fantasy"] },
    { anilist_id: 9, status: "DROPPED", genres: ["Drama"] }], prefs);
  assert.deepEqual(result.map(e => e.anilist_id), [2, 5]);
  assert.match(result[0].suggestion_reason, /Fantasy/);
});

test("expired sessions and oversize bodies fail before account writes", async t => {
  const h = harness(t), token = await h.connect();
  await h.env.DB.prepare("UPDATE sessions SET expires=0 WHERE hash=?").bind(await digest(token)).run();
  assert.equal((await h.request("state", token)).status, 401);
  assert.equal((await h.request("connect", "", { token: "x".repeat(70000), account: "alpha" })).status, 413);
});

test("direct connection never trusts a claimed AniList ID to grant vault access", async t => {
  const h = harness(t);
  const input = { token: "alpha-anilist-secret", account: "alpha", user_id: 10, transport: "client-direct" };
  const first = await h.request("connect", "", input), alpha = (await first.json()).token;
  assert.equal(first.status, 200);
  assert.equal(h.calls.length, 0, "no AniList fetch from blocked Cloudflare egress");
  await h.request("preferences", alpha, { preferences: { favorite_genres: ["Fantasy"] }, version: 0 });
  const forged = await h.request("connect", "", { ...input, token: "different-credential" });
  const other = (await forged.json()).token;
  assert.deepEqual((await (await h.request("state", other)).json()).preferences, {});
  assert.equal((await (await h.request("credentials", other)).json()).token, "different-credential");
  assert.equal((await (await h.request("credentials", alpha)).json()).token, input.token);
  const repeat = (await (await h.request("connect", "", input)).json()).token;
  assert.deepEqual((await (await h.request("state", repeat)).json()).preferences.favorite_genres, ["Fantasy"]);
  assert.ok(!(await (await h.request("state", repeat)).text()).includes(input.token));
  assert.equal((await h.request("credentials")).status, 401);
});

test("direct clients safely migrate legacy vaults and require a live account-scoped lease", async t => {
  const h = harness(t), legacy = await h.connect();
  const direct = await h.request("connect", "", { token: "alpha-anilist-secret", account: "alpha", user_id: 10, transport: "client-direct" });
  assert.equal(direct.status, 200);
  const alpha = (await direct.json()).token, beta = await h.connect("beta");
  const { lease } = await (await h.request("sync/begin", alpha, {})).json();
  assert.equal((await h.request("sync/begin", legacy, {})).status, 409);
  assert.equal((await h.request("library", beta, { lease, library: [] })).status, 409);
  await h.request("sync/release", beta, { lease });
  assert.equal((await h.request("sync/begin", alpha, {})).status, 409);
  const entries = [{ anilist_id: 1, title: "Saved", progress: 4, cover: "javascript:bad", token: "discard me" }];
  assert.equal((await h.request("library", alpha, { lease, library: entries })).status, 200);
  const state = await (await h.request("state", legacy)).json();
  assert.equal(state.library[0].progress, 4);
  assert.equal(state.library[0].cover, "");
  assert.equal(state.library[0].token, undefined);
  assert.equal((await h.request("library", alpha, { lease, library: [] })).status, 409);
  const next = await (await h.request("sync/begin", alpha, {})).json();
  await h.env.DB.prepare("UPDATE accounts SET sync_until=0 WHERE id=10").run();
  assert.equal((await h.request("library", alpha, { lease: next.lease, library: [] })).status, 409);
});

test("paired browser verifies Viewer, checks conflicts, and preserves confirmed writes on snapshot failure", async t => {
  const h = harness(t), token = await h.connect();
  const api = async (path, input) => {
    const response = await h.request(path, token, input), body = await response.json();
    if (!response.ok) throw new Error(body.error);
    return body;
  };
  const client = createAniList(api);
  const entries = await client.refresh();
  assert.equal(entries[0].progress, 3);
  await assert.rejects(client.progress({ id: 1, expected: 1, progress: 4 }), /progress changed/);
  assert.equal(h.calls.filter(c => c.query.includes("mutation")).length, 0);
  const done = await client.progress({ id: 1, expected: 3, progress: 12 });
  assert.equal(done.status, "COMPLETED");
  assert.equal((await api("state")).library[0].progress, 12);
  const broken = createAniList(async (path, input) => {
    if (path === "library") throw new Error("Cloud offline");
    return api(path, input);
  });
  const saved = await broken.progress({ id: 1, expected: 12, progress: 4 });
  assert.equal(saved.progress, 4);
  assert.match(saved.warning, /saved to AniList/);
  const mismatch = createAniList(async path => path === "credentials" ?
    { token: "beta-anilist-secret", user_id: 10, account: "alpha" } : api(path));
  await assert.rejects(mismatch.refresh(), /account mismatch/);
});

test("a paired list edit rechecks the active session after AniList reads and before sending a mutation",async t=>{
  const h=harness(t),web=pairedBrowser(h);
  const alice=await h.connect(),bob=await h.connect("beta");
  const first=await web.pair(alice);
  await web.pair(bob);
  const client=createAniList(async(path,data)=>{
    const response=await web.request(path,data);
    const result=await response.json();
    if(!response.ok)throw new Error(result.error);
    return result;
  });
  const fetchBefore=globalThis.fetch;
  let mutations=0;
  t.mock.method(globalThis,"fetch",async(url,init)=>{
    const {query}=JSON.parse(init.body);
    if(query.includes("mutation"))mutations++;
    if(query.includes("mediaListEntry")){
      assert.equal((await web.request("paired/switch",{id:first.active})).status,200);
      return Response.json({data:{Viewer:{id:20},Media:{episodes:12,mediaListEntry:null}}});
    }
    return fetchBefore(url,init);
  });
  await assert.rejects(client.entry({id:1,progress:1,status:"CURRENT",score:80}),/paired account changed/);
  assert.equal(mutations,0);
  assert.equal((await web.accounts()).active,first.active);
});
