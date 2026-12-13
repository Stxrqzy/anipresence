// Independent sessions, active first, in one HttpOnly cookie. The menu only
// receives opaque selectors, never the session secrets or credential hashes.
const jar = "__Host-ap_pairs", pending = "__Host-ap_pending", limit = 16;
const get = (request,name) => request.headers.get("Cookie")?.split(/;\s*/)
  .find(part=>part.startsWith(name+"="))?.slice(name.length+1) || "";
const cookie = (name,value,age) =>
  `${name}=${value}; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=${age}`;
const valid = value => typeof value==="string" && /^[a-f0-9]{64}$/.test(value);
const now = () => Math.floor(Date.now()/1000);

export async function paired(request,env,{digest,random,decrypt,json,body,HttpError,session}) {
  const url = new URL(request.url);
  const prefix = "/api/paired/";
  const action = url.pathname.startsWith(prefix) ? url.pathname.slice(prefix.length) : null;
  const post = request.method==="POST";
  const fail = (status,message) => { throw new HttpError(status,message); };
  if (url.protocol!=="https:" || (post && request.headers.get("Origin")!==url.origin))
    fail(403,"Open the Companion over HTTPS in this browser.");
  const db = (sql,...args) => env.DB.prepare(sql).bind(...args);
  const packed = get(request,jar);
  const values = packed ? packed.split(".") : [get(request,"ap_session")];
  const nonce = packed ? values.shift() : "";
  if (values.length>limit || (packed && !valid(nonce))) fail(401,"Invalid device session.");
  const secrets = [...new Set(values.filter(valid))];
  const hashes = await Promise.all(secrets.map(digest));
  const rows = hashes.length ? (await db(`SELECT s.hash,a.username,COALESCE(a.anilist_id,a.id) AS user_id
    FROM sessions s JOIN accounts a ON a.id=s.account_id WHERE s.expires>? AND s.hash IN
    (${hashes.map(()=>"?").join(",")})`,now(),...hashes).all()).results : [];
  const profiles = rows.map(row=>({...row,secret:secrets[hashes.indexOf(row.hash)],id:row.hash.slice(0,24)}))
    .sort((a,b)=>hashes.indexOf(a.hash)-hashes.indexOf(b.hash));
  const active = profiles[0]?.id || null;
  const revision = await digest("paired:"+nonce+":"+profiles.map(p=>p.hash).join("."));
  if (action==="accounts" && !post)
    return json({active,revision,accounts:profiles.map(({id,username,user_id})=>({id,username,user_id}))});
  if (action===null && !active) fail(401,"Pair this browser from AniPresence desktop.");
  if (request.headers.get("X-AP-Profile")!==`${active || "none"}:${revision}`)
    fail(409,"The paired account changed. Reload this tab.");
  if (action===null) return profiles[0].hash;
  if (!post) fail(405,"Method not allowed.");
  const input = await body(request,1024);
  const finish = async (keep,remove=[]) => {
    if (remove.length) await db(`DELETE FROM sessions WHERE hash IN (${remove.map(()=>"?").join(",")})`,
      ...remove.map(p=>p.hash)).run();
    const response = json({ok:true});
    response.headers.append("Set-Cookie",cookie(jar,keep.length?[random(),...keep.map(p=>p.secret)].join("."):"",
      keep.length?30*86400:0));
    response.headers.append("Set-Cookie",cookie("ap_session","",0));
    response.headers.append("Set-Cookie",cookie(pending,"",0));
    return response;
  };
  if (action==="claim") {
    if (!valid(input?.code)) fail(400,"Enter a valid pairing link.");
    // Consume the original link once. Until the browser checks Viewer the
    // pending pairing cannot replace an existing session.
    const secret = random();
    const proof = await db(`UPDATE pairings SET hash=? WHERE hash=? AND expires>? RETURNING account_id`,
      await digest("pending:"+secret),await digest(input.code),now()).first();
    if (!proof) fail(401,"This link expired or was already used. Choose Pair device again.");
    const row = await db("SELECT username,token,COALESCE(anilist_id,id) AS user_id FROM accounts WHERE id=?",proof.account_id).first();
    if (!row) fail(401,"This desktop has disconnected.");
    return json({ticket:await digest("confirm:"+secret),account:row.username,user_id:row.user_id,
      token:await decrypt(row.token,env)},200,{"Set-Cookie":cookie(pending,secret,600)});
  }
  if (action==="add") {
    const secret = get(request,pending);
    if (!valid(secret) || input?.ticket!==await digest("confirm:"+secret)) fail(409,"Pairing changed. Open a new link.");
    const proof = await db(`DELETE FROM pairings WHERE hash=? AND expires>? RETURNING account_id`,
      await digest("pending:"+secret),now()).first();
    if (!proof) fail(401,"Pairing expired. Choose Pair device again.");
    const row = await db("SELECT COALESCE(anilist_id,id) AS user_id FROM accounts WHERE id=?",proof.account_id).first();
    if (!row || row.user_id!==input.user_id) fail(403,"The paired AniList account did not match.");
    // Only the consumed link chooses a vault. An ID can never grant access.
    const keep = profiles.filter(p=>p.user_id!==row.user_id);
    if (keep.length>=limit) fail(409,`Remove an account before pairing more than ${limit}.`);
    return finish([{secret:await session(env,proof.account_id)},...keep],profiles.filter(p=>p.user_id===row.user_id));
  }
  if (action==="logout-all") return finish([],profiles);
  const target = profiles.find(p=>p.id===input?.id);
  if (!target) fail(404,"This account isn't paired in this browser.");
  const other = profiles.filter(p=>p!==target);
  if (action==="switch") return finish([target,...other]);
  if (action==="remove") return finish(other,[target]);
  fail(404,"Unknown pairing action.");
}
