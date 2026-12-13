import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { Miniflare } from "miniflare";
import { once } from "node:events";
import { backend } from "../backend/server.mjs";

// Node's fetch options differ from workerd's. Keep the real fetch, cookies,
// Web Crypto and D1 stack, intercepting only the outbound HTTP service.
for (const remote of [false,true]) test(`workerd OAuth, session and redirect handling (${remote?"Node backend":"direct"})`, async t => {
  const origin = "https://companion.example";
  const tokenURL = "https://anilist.co/api/v2/oauth/token";
  const graphql = "https://graphql.anilist.co/";
  const calls = [];
  let redirectAt, backendFailure, invalidToken;
  async function upstream(request) {
    calls.push(request.url);
    if (request.url === redirectAt) return Response.redirect("https://untrusted.example/", 307);
    const doc = await request.json();
    if (request.url === tokenURL && doc.code === "fixture" && doc.client_secret === "unit-test-only")
      return Response.json({access_token:"unit-test-grant", expires_in:3600});
    if (request.url === graphql && request.headers.get("Authorization") === "Bearer unit-test-grant") {
      if (invalidToken) return Response.json({errors:[{message:"Invalid token"}]},{status:400});
      const data={Viewer:{id:7,name:"Example"}, MediaListCollection:{lists:[]}};
      if (doc.query.includes("mediaListEntry")) data.Media={episodes:12,mediaListEntry:null};
      if (doc.query.includes("SaveMediaListEntry"))
        data.SaveMediaListEntry={userId:7,mediaId:doc.variables.id,...doc.variables,updatedAt:99};
      return Response.json({data});
    }
    return new Response(null,{status:401});
  }
  const source = name => ({type:"esm",contents:readFileSync(new URL(`../${name}`, import.meta.url),"utf8")});
  const text = value => ({type:"text",value});
  const key = "ab".repeat(32), host = "https://backend.example";
  let local;
  if (remote) {
    const service=backend({COMPANION_ORIGIN:origin,ANILIST_CLIENT_ID:"123",
      ANILIST_CLIENT_SECRET:"unit-test-only",ANILIST_BACKEND_KEY:key},
      (url,init)=>upstream(new Request(url,init)));
    service.listen(0,"127.0.0.1");
    await once(service,"listening");
    t.after(()=>new Promise(resolve=>service.close(resolve)));
    local=`http://127.0.0.1:${service.address().port}`;
    assert.equal((await fetch(local+"/health")).status,200);
    const post=(body,secret=key)=>fetch(local+"/v1/anilist",{method:"POST",
      headers:{"Content-Type":"application/json",Authorization:`Bearer ${secret}`},
      body:JSON.stringify({origin,client:"123",...body})});
    assert.equal((await post({operation:"exchange",code:"fixture"},"00".repeat(32))).status,403);
    assert.equal((await post({origin:"https://other.example"})).status,409);
    assert.equal((await (await post({operation:"unknown",query:"{ Viewer { id } }"})).json()).status,400);
    assert.equal((await post({code:"a".repeat(33000)})).status,413);
    assert.deepEqual(calls,[]);
  }
  async function transport(request) {
    if (!remote) return upstream(request);
    assert.equal(request.url,host+"/v1/anilist");
    assert.equal(request.headers.get("Authorization"),"Bearer "+key);
    const body=await request.text();
    assert.doesNotMatch(body,/unit-test-only|test-only-encryption-key|__Host-|client_secret/);
    if (backendFailure) return backendFailure();
    return fetch(local+"/v1/anilist",{method:"POST",body,
      headers:{"Content-Type":request.headers.get("Content-Type"),Authorization:request.headers.get("Authorization")}});
  }
  const mf = new Miniflare({workers:[{
    config:{
      name:"companion-test", compatibilityDate:"2026-11-01",
      manifest:{mainModule:"src/worker.js",modules:Object.fromEntries(
        ["src/worker.js","src/oauth.js","src/paired.js","backend/provider.mjs"].map(name=>[name,source(name)]))},
      env:{DB:{type:"d1",id:"unit-test"},COMPANION_ORIGIN:text(origin),ENABLE_WEB_OAUTH:text("true"),
        TOKEN_KEY:text("test-only-encryption-key-for-workerd"),
        ANILIST_CLIENT_ID:text("123"),...(remote?
          {ANILIST_BACKEND_ORIGIN:text(host),ANILIST_BACKEND_KEY:text(key)}:
          {ANILIST_CLIENT_SECRET:text("unit-test-only")})}
    },
    dev:{outboundService:{type:"fetcher",handler:transport}}
  }]});
  t.after(() => mf.dispose());
  const db = await mf.getD1Database("DB");
  const migrations = new URL("../migrations/",import.meta.url);
  for (const name of readdirSync(migrations).filter(n => n.endsWith(".sql")).sort()) {
    const sql = readFileSync(new URL(name,migrations),"utf8").replace(/--[^\n]*/g,"");
    await db.batch(sql.split(";").filter(s => s.trim()).map(s => db.prepare(s)));
  }
  const api = (path, init) => mf.dispatchFetch(origin+"/api/cloud/"+path,{redirect:"manual",...init});
  async function callback() {
    const login = await api("login",{method:"POST",headers:{Origin:origin,"Content-Type":"application/json"},body:"{}"});
    const state = new URL((await login.json()).url).searchParams.get("state");
    return api(`callback?code=fixture&state=${state}`,{headers:{Cookie:login.headers.get("Set-Cookie").split(";")[0]}});
  }
  for (redirectAt of [tokenURL,graphql]) {
    calls.length=0;
    const failed = await callback();
    assert.deepEqual(calls,redirectAt===tokenURL?[tokenURL]:[tokenURL,graphql]);
    assert.equal(failed.headers.get("Location"),redirectAt===tokenURL?"/?auth=token":"/?auth=viewer");
    assert.doesNotMatch(failed.headers.get("Set-Cookie"),/__Host-ap_device/);
  }
  redirectAt=undefined;
  if (remote) {
    backendFailure=()=>Response.redirect("https://untrusted.example/",307);
    assert.equal((await callback()).headers.get("Location"),"/?auth=token");
    backendFailure=null;
  }
  const completed=await callback();
  assert.equal(completed.status,303);
  assert.equal(completed.headers.get("Location"),"/");
  const cookie=completed.headers.getSetCookie().find(c=>c.startsWith("__Host-ap_device=")).split(";")[0];
  const accounts=await (await api("accounts",{headers:{Cookie:cookie}})).json();
  assert.equal(accounts.active,7);
  const headers={Cookie:cookie,"X-AP-Profile":`7:${accounts.revision}`};
  if (remote) {
    backendFailure=()=>new Response(null,{status:401});
    assert.equal((await api("state",{headers})).status,502);
    backendFailure=null;
  }
  const state=await api("state",{headers});
  assert.equal(state.status,200);
  assert.equal((await state.json()).account,"Example");
  const saved=await api("entry",{method:"POST",headers:{...headers,Origin:origin,"Content-Type":"application/json"},
    body:JSON.stringify({id:42,progress:1,status:"CURRENT",score:80,expected:null})});
  assert.equal(saved.status,200);
  assert.equal((await saved.json()).updated,99);
  invalidToken=true;
  assert.equal((await api("state",{headers})).status,401);
  assert.equal((await db.prepare("SELECT token FROM web_profiles WHERE uid=7").first()).token,"");
});
