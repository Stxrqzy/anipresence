import { createAniList } from "./anilist.js";
const $=id=>document.getElementById(id);
const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;};
let state=null,page="library",generation=0,discovery=[],season=["WINTER","SPRING","SUMMER","FALL"][Math.floor(new Date().getMonth()/3)],year=new Date().getFullYear(),mode="season",discoverPage=1,hasNext=false;
const genres=["Action","Adventure","Comedy","Drama","Fantasy","Horror","Mystery","Romance","Sci-Fi","Slice of Life","Sports","Supernatural","Thriller"];
function notice(message){$("notice").textContent=message||"";const detail=$("detail-notice");if(detail&&$("details").open)detail.textContent=message||"";}
let device=null, scope=new AbortController(), switching=false;
const cache=new Map();
const channel=typeof BroadcastChannel==="function"?new BroadcastChannel("ap-profile"):null;
if(channel)channel.onmessage=()=>{reset();location.reload();};
async function api(path,data){
  const session=scope;
  const headers=data===undefined?{}:{"Content-Type":"application/json"};
  if(device)headers["X-AP-Profile"]=`${device.active}:${device.revision}`;
  const prefix=device&&!path.startsWith("cloud/")?"cloud/":"";
  const response=await fetch("/api/"+prefix+path,{credentials:"same-origin",method:data===undefined?"GET":"POST",
    headers,signal:session.signal,body:data===undefined?undefined:JSON.stringify(data)});
  const result=await response.json();
  session.signal.throwIfAborted();
  if(!response.ok){
    if(response.status===401 && path!=="cloud/accounts" && path!=="pair"){
      if(device)cache.delete(device.active);
      showPairing();
    }
    const error=new Error(result.error||"Request failed");error.status=response.status;throw error;
  }
  return result;
}
function button(caption,action,cls){const b=node("button",caption,cls);b.addEventListener("click",async()=>{
  const run=scope;b.disabled=true;try{await action();}catch(error){if(run===scope||error.status===401)notice(error.message);}finally{b.disabled=false;}});return b;}
function image(entry){const img=node("img");img.src=/^https:\/\//.test(entry.cover||"")?entry.cover:"/icon.png";img.alt="";img.loading="lazy";img.addEventListener("error",()=>{img.src="/icon.png";},{once:true});return img;}
const anilist=createAniList(api);
function reset(){
  scope.abort();scope=new AbortController();state=null;anilist.forget();generation++;discovery=[];notified.clear();
  page="library";mode="season";year=new Date().getFullYear();season=["WINTER","SPRING","SUMMER","FALL"][Math.floor(new Date().getMonth()/3)];
  $("details").close();$("accounts").close();
  for(const id of ["tools","content","account","profiles","detail-content","sync-time","eyebrow"])$(id).replaceChildren();
  for(const id of ["app","nav","refresh","pairing","account"])$(id).hidden=true;
  document.body.classList.remove("light","oled","signed");notice("");
}
function showPairing(){reset();$("pairing").hidden=false;if(device){$("account").hidden=false;$("account").textContent="Accounts";}}
function display(snapshot){
  state=snapshot;
  if(device)cache.set(device.active,snapshot);
  document.body.classList.add("signed");
  $("pairing").hidden=true;$("app").hidden=false;$("nav").hidden=false;$("refresh").hidden=false;
  $("account").hidden=false;$("account").replaceChildren(image({cover:state.avatar}),node("span",state.account+" ▾"));
  applyTheme();$("sync-time").textContent=state.synced_at?`Synced ${new Date(state.synced_at*1000).toLocaleString()}`:"Sync AniList for the latest changes";
}
async function loadState(){const snapshot=await api("state");if(device&&snapshot.uid!==device.active)throw new Error("Account changed. Reload this tab.");display(snapshot);}
function applyTheme(){document.body.classList.toggle("oled",state?.preferences.theme==="oled");document.body.classList.toggle("light",state?.preferences.theme==="light"||(state?.preferences.theme==="system"&&matchMedia("(prefers-color-scheme: light)").matches));}
async function login(){
  $("accounts").close();$("login").disabled=true;notice("Opening AniList…");
  try{const result=await api("cloud/login",{});sessionStorage.setItem("ap-login","pending");location.assign(result.url);}
  catch(error){notice(error.message);$("login").disabled=false;}
}
$("login").onclick=login;
async function change(action,id){
  if(switching)return;
  switching=true;
  reset();notice("AniPresence · Switching profile…");
  try{
    await api(action,{id});
    if(action==="remove")cache.delete(id);
    if(action==="logout-all")cache.clear();
    channel?.postMessage("changed");
    device=null;
    if(action==="logout-all"){showPairing();return;}
    await start();
  }catch(error){showPairing();notice(error.message);}
  finally{switching=false;}
}
function accounts(manage=false){
  const box=$("profiles");box.replaceChildren();
  for(const p of device?.accounts||[]){
    const selected=p.uid===device.active;
    const b=button("",()=>selected?$("accounts").close():change("switch",p.uid));
    b.append(image({cover:p.avatar}),node("span",p.username+" · "+(p.connected?"Connected":"Reconnect")+(selected?" ✓":"")));
    b.setAttribute("aria-current",String(selected));box.append(b);
    if(manage)box.append(button("Remove "+p.username+" from this device",()=>change("remove",p.uid)));
  }
  box.append(button(device?"Add account":"Continue with AniList",login,"primary"),
    node("span","For another account, switch users on anilist.co first. Authorizing the same account renews its session.","muted"));
  if(device){
    if(!manage)box.append(button("Manage accounts",()=>accounts(true)));
    box.append(button("Sign out of this account",()=>change("remove",device.active)),
      button("Sign out of all accounts",()=>change("logout-all")));
  }else box.append(button("Sign out of paired device",async()=>{await api("logout",{});showPairing();}));
  if(!$("accounts").open)$("accounts").showModal();
}
$("account").onclick=()=>accounts();
$("close-accounts").onclick=()=>$("accounts").close();
function poster(entry){const card=button("",()=>openDetails(entry),"poster");card.append(image(entry),node("h3",entry.title));
  card.append(node("span",entry.progress!==undefined?`${entry.progress} / ${entry.episodes||"?"} watched`:[entry.format,entry.season_year,entry.mean_score?`★ ${(entry.mean_score/10).toFixed(1)}`:""].filter(Boolean).join(" · "),"meta"));
  if(entry.suggestion_reason)card.append(node("span",entry.suggestion_reason,"reason"));return card;}
function renderGrid(entries){const grid=node("div",undefined,"grid");for(const e of entries)grid.append(poster(e));$("content").replaceChildren(entries.length?grid:node("div","No anime here yet. Try another filter or sync your library.","empty"));}
function select(values,current,changed,label){const box=node("select");box.setAttribute("aria-label",label);for(const [value,title]of values){const o=node("option",title);o.value=value;box.append(o);}box.value=String(current);box.addEventListener("change",()=>changed(box.value));return box;}
async function render(){
  if(!state)return;const token=++generation;notice("");$("tools").replaceChildren();$("content").replaceChildren();
  for(const b of document.querySelectorAll("nav button"))b.setAttribute("aria-current",b.dataset.page===page?"page":"false");
  $("title").textContent={library:"Your library",discover:"Discover",calendar:"Airing calendar",settings:"Make it yours"}[page];
  $("eyebrow").textContent={library:"YOUR COLLECTION",discover:"A NEW SEASON. A NEW STORY.",calendar:"THIS WEEK & BEYOND",settings:"CONNECTED TO "+state.account.toUpperCase()}[page];
  if(page==="library"){
    const search=node("input");search.placeholder="Find an anime…";search.setAttribute("aria-label","Search library");
    let status="CURRENT";const draw=()=>renderGrid(state.library.filter(e=>(!status||e.status===status||status==="CURRENT"&&e.status==="REPEATING")&&e.title.toLowerCase().includes(search.value.toLowerCase())));
    search.addEventListener("input",draw);
    $("tools").append(search,select([["CURRENT","Watching"],["COMPLETED","Completed"],["PLANNING","Planning"],["PAUSED","Paused"],["DROPPED","Dropped"],["","All anime"]],status,v=>{status=v;draw();},"Library status"));draw();
  }else if(page==="discover"){
    const search=node("input");search.placeholder="Search all anime";search.setAttribute("aria-label","Search AniList");
    const find=button("Search",async()=>{
      const text=search.value.trim();if(!text)return;
      const current=++generation;
      const entries=await anilist.search(text);
      if(current===generation)renderGrid(entries);
    });
    search.onkeydown=e=>{if(e.key==="Enter")find.click();};
    $("tools").append(search,find,select([["season","This season"],["personal","For you"]],mode,v=>{mode=v;render();},"Discovery mode"),
      select(["WINTER","SPRING","SUMMER","FALL"].map(s=>[s,s[0]+s.slice(1).toLowerCase()]),season,v=>{season=v;render();},"Season"),
      select(Array.from({length:new Date().getFullYear()-1988},(_,i)=>[new Date().getFullYear()+1-i,String(new Date().getFullYear()+1-i)]),year,v=>{year=Number(v);render();},"Year"));
    const skeleton=node("div",undefined,"grid");for(let i=0;i<8;i++)skeleton.append(node("div",undefined,"skeleton"));$("content").append(skeleton);
    try{const result=await anilist.discover(season,year,1,mode,state);
      if(token!==generation)return;discovery=result.entries;discoverPage=1;hasNext=result.hasNextPage;renderDiscovery();
    }catch(error){if(token===generation){$("content").replaceChildren(node("div",error.message,"empty"),button("Retry",render));}}
  }else if(page==="calendar"){
    const rows=state.library.filter(e=>e.airing_at&&e.airing_at*1000>Date.now()-3600000).sort((a,b)=>a.airing_at-b.airing_at);let day="";
    for(const e of rows){const date=new Date(e.airing_at*1000),label=date.toLocaleDateString(undefined,{weekday:"long",month:"short",day:"numeric"});
      if(label!==day){$("content").append(node("h2",label));day=label;}
      const row=node("div",undefined,"schedule"),info=node("div");info.append(node("h3",e.title),node("span",`Episode ${e.next_episode} · ${date.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"})} local`,"meta"));
      row.append(image(e),info,button("Details",()=>openDetails(e)));$("content").append(row);}
    if(!rows.length)$("content").append(node("div","No announced upcoming episodes in your library. Sync AniList to refresh the schedule.","empty"));
  }else renderSettings();
}
function renderDiscovery(){renderGrid(discovery);if(hasNext)$("content").append(button("More anime",async()=>{
  const token=generation;const result=await anilist.discover(season,year,discoverPage+1,mode,state);
  if(token!==generation)return;discoverPage++;discovery.push(...result.entries);hasNext=result.hasNextPage;renderDiscovery();
},"more"));}
async function savePreferences(prefs){
  try{const result=await api("preferences",{preferences:prefs,version:state.version});Object.assign(state,result);applyTheme();}
  catch(error){if(error.status===409)await loadState();throw error;}
}
function openDetails(entry){
  const saved=state.library.find(e=>e.anilist_id===entry.anilist_id);entry={...entry,...saved};
  const host=$("detail-content");host.replaceChildren();const hero=node("div",undefined,"detail-hero"),info=node("div");
  const detailNotice=node("p");detailNotice.id="detail-notice";detailNotice.setAttribute("role","status");host.append(detailNotice);
  info.append(node("h2",entry.title),node("p",[entry.format,entry.season_year,...entry.genres].filter(Boolean).join(" · "),"meta"));hero.append(image(entry),info);host.append(hero);
  if(entry.suggestion_reason)host.append(node("p",entry.suggestion_reason,"reason"));
  const actions=node("div",undefined,"actions");
  for(const [label,url]of [["AniList",`https://anilist.co/anime/${entry.anilist_id}`],["Watch trailer",entry.trailer_url]])if(url){
    const link=node("a",label);link.href=url;link.target="_blank";link.rel="noopener noreferrer";actions.append(link);}
  host.append(actions);
  const providers={"ani.pm":"https://ani.pm/anime?q=","Crunchyroll":"https://www.crunchyroll.com/search?q=",
    "Netflix":"https://www.netflix.com/search?q=","HIDIVE":"https://www.hidive.com/search?q="};
  const provider=state.preferences.streaming_site||"Crunchyroll",watch=node("a",`Find on ${provider}`);
  watch.href=(providers[provider]||providers.Crunchyroll)+encodeURIComponent(entry.title);
  watch.target="_blank";watch.rel="noopener noreferrer";actions.prepend(watch);
  if(device){
    const editor=node("div",undefined,"editor");
    const status=select([["CURRENT","Watching"],["PLANNING","Plan to watch"],["COMPLETED","Completed"],
      ["PAUSED","Paused"],["DROPPED","Dropped"],["REPEATING","Rewatching"]],saved?.status||"PLANNING",()=>{},"List status");
    const number=(value,max)=>{const box=node("input");box.type="number";box.min=0;box.max=max;box.value=value||0;return box;};
    const progress=number(entry.progress,entry.episodes||10000),rating=number(entry.score,100);
    for(const [label,control] of [["Status",status],["Episodes watched",progress],["Score / 100 · 0 clears",rating]]){
      const wrap=node("label",label);wrap.append(control);editor.append(wrap);
    }
    editor.append(button(saved?"Save to AniList":"Add to AniList",async()=>{
      const result=await api("entry",{id:entry.anilist_id,progress:progress.valueAsNumber,status:status.value,
        score:rating.valueAsNumber,expected:saved?.updated??null,was:saved&&{progress:saved.progress,status:saved.status,score:saved.score}});
      if(saved)Object.assign(saved,result);else state.library.push({...entry,...result});
      $("details").close();await render();notice("Saved to AniList.");
    },"primary"));host.append(editor);
  }else if(saved){host.append(node("p","Episode progress","eyebrow"));const editor=node("div",undefined,"progress-editor"),input=node("input");
    input.type="number";input.min="0";input.max=String(entry.episodes||10000);input.value=entry.progress;input.setAttribute("aria-label","Episodes watched");
    editor.append(input,button("Save to AniList",async()=>{
      const result=await anilist.progress({id:entry.anilist_id,progress:Number(input.value),expected:entry.progress});
      Object.assign(saved,{progress:result.progress,status:result.status});$("details").close();render();notice(result.warning||"Progress saved to AniList.");
    },"primary"));host.append(editor,node("p","AniList tracks a running total of watched episodes.","muted"));
  }else host.append(node("p","Add this title through AniList or your desktop to track it here.","muted"));
  const feedback=node("div",undefined,"actions");
  for(const [label,vote]of [["More like this","like"],["Not interested","hide"]])feedback.append(button(label,async()=>{
    const prefs=structuredClone(state.preferences);prefs.feedback={...(prefs.feedback||{}),[entry.anilist_id]:{vote,genres:entry.genres}};
    await savePreferences(prefs);$("details").close();await render();notice("Your recommendations have been updated.");
  }));host.append(feedback);
  $("details").showModal();
}
function renderSettings(){
  const prefs=structuredClone(state.preferences),panel=node("div",undefined,"panel");panel.append(node("h2","Your taste"));
  panel.append(node("p","Ratings and dropped anime influence your recommendations. Choose favorites to strengthen matches, or avoid genres entirely.","muted"));
  for(const [key,title]of [["favorite_genres","Favorite genres"],["avoid_genres","Avoid genres"]]){
    panel.append(node("h3",title));const chips=node("div",undefined,"chips");
    for(const g of genres){const b=node("button",g,(prefs[key]||[]).includes(g)?"active":"");b.setAttribute("aria-pressed",String((prefs[key]||[]).includes(g)));
      b.onclick=()=>{const values=new Set(prefs[key]||[]);values.has(g)?values.delete(g):values.add(g);prefs[key]=[...values];b.classList.toggle("active",values.has(g));b.setAttribute("aria-pressed",String(values.has(g)));};chips.append(b);}panel.append(chips);}
  panel.append(node("label","Theme"),select([["system","System"],["dark","Dark"],["light","Light"],["oled","OLED"]],prefs.theme||"system",v=>prefs.theme=v,"Theme"));
  panel.append(node("label","Preferred streaming service"),select(["ani.pm","Crunchyroll","Netflix","HIDIVE"].map(s=>[s,s]),
    prefs.streaming_site||"Crunchyroll",v=>prefs.streaming_site=v,"Preferred streaming service"));
  panel.append(button("Save preferences",async()=>{await savePreferences(prefs);notice(device?"Preferences saved for this account on this device.":"Preferences synced across paired devices.");},"primary"));
  panel.append(button("Reset feedback",async()=>{prefs.feedback={};await savePreferences(prefs);notice("Recommendation feedback reset.");}));
  const notifications=node("div",undefined,"panel");notifications.append(node("h2","Airing reminders"),node("p","Get reminders while this companion is open. Your browser must support notifications; background push is not enabled.","muted"));
  notifications.append(button("Enable reminders",async()=>{
    if(!("Notification"in window))throw new Error("Notifications are not supported in this browser.");
    if(await Notification.requestPermission()!=="granted")throw new Error("Notification permission was not granted.");
    prefs.notifications=true;await savePreferences(prefs);notice("Reminders enabled while the companion is open.");
  }));
  notifications.append(button("Disable reminders",async()=>{prefs.notifications=false;await savePreferences(prefs);notice("Reminders disabled.");}));
  const devices=node("div",undefined,"panel");devices.append(node("h2","Your connection"),node("p",`Paired with ${state.account}. Credentials are encrypted on Cloudflare; this paired browser contacts AniList directly. Signing out removes this device's session.`,"muted"));
  devices.append(button("Sign out",async()=>{await api("logout",{});showPairing();}));
  devices.append(button("Disconnect all devices & delete cloud data",async()=>{
    if(!confirm("Remove all paired sessions and cloud data? Your AniList library is kept."))return;
    await api("revoke",{});showPairing();
  }));
  const continuity=node("div",undefined,"panel"),summary=node("p","Load a timestamp shared by a paired desktop. Handoffs expire after seven days.","muted");
  let handoff=null;
  const clear=button("Clear shared position",async()=>{
    if(!handoff?.position)return;
    await api("continuity",{version:handoff.version,position:null});
    handoff=null;clear.hidden=true;summary.textContent="Shared position cleared.";
  });
  clear.hidden=true;
  continuity.append(node("h2","Continue on another device"),summary,button("Load shared position",async()=>{
    const result=await api("continuity");
    if(!state || result.account!==state.account || !continuity.isConnected)return;
    handoff=result;clear.hidden=!result.position;
    if(!result.position){summary.textContent="No shared position.";return;}
    const {media,unit,timestamp}=result.position,id=Number(media.split(":")[2]);
    const entry=state.library.find(e=>e.anilist_id===id);
    summary.textContent=`${entry?.title||"AniList #"+id} · Episode ${unit} · ${Math.floor(timestamp/60)}:${String(Math.floor(timestamp%60)).padStart(2,"0")} `;
    if(entry)summary.append(button("Find episode",()=>openDetails(entry)));
  }),clear);
  if(device){
    const stats=state.stats||{};
    devices.replaceChildren(node("h2",state.account),node("p",
      `${stats.count??"—"} anime · ${stats.episodesWatched??"—"} episodes · ${stats.minutesWatched??"—"} minutes on AniList · Mean score ${stats.meanScore??"—"}`,"muted"),
      button("Manage accounts",()=>accounts(true)),node("h3","Desktop connection"),
      node("p",state.linked?"Linked · Only explicitly shared positions are available.":"Optional · Link for shared playback positions and import supported preferences if this profile is new. Journals and bookmarks remain local.","muted"));
    devices.append(button(state.linked?"Unlink desktop":"Link existing paired browser",async()=>{
      if(!state.linked&&!confirm("Link the same AniList account for shared positions and import preferences if you haven’t saved any here?"))return;
      await api(state.linked?"unlink":"link",{confirm:true});await loadState();await render();
    }));
    $("content").append(devices,panel,notifications);
    if(state.linked)$("content").append(continuity);
  }else $("content").append(panel,notifications,continuity,devices);
}
$("close-details").onclick=()=>$("details").close();
$("refresh").onclick=async()=>{$("refresh").disabled=true;const run=scope;try{if(!device)await anilist.refresh();await loadState();await render();notice("AniList is up to date.");}catch(error){if(run===scope||error.status===401)notice(error.message);}finally{$("refresh").disabled=false;}};
for(const b of document.querySelectorAll("nav button"))b.onclick=()=>{page=b.dataset.page;render();};
const notified=new Set();
setInterval(()=>{if(!state?.preferences.notifications||!("Notification"in window)||Notification.permission!=="granted")return;
  for(const e of state.library){const id=`${e.anilist_id}:${e.next_episode}`;if(e.airing_at*1000<=Date.now()&&e.airing_at*1000>Date.now()-300000&&!notified.has(id)){
    notified.add(id);new Notification(e.title,{body:`Episode ${e.next_episode} is scheduled to air now.`,icon:"/icon.png"});}}},60000);
async function start(){
  const run=scope;
  const code=new URLSearchParams(location.hash.slice(1)).get("pair"),auth=new URLSearchParams(location.search).get("auth");
  history.replaceState(null,"",location.pathname);
  const message={
    denied:"Authorization declined.",invalid:"Invalid or expired login. Try again.",
    exchange:"AniList rejected the sign-in code. Start a new sign-in. If this repeats, ask the host to check the OAuth client and callback.",
    token:"The Companion could not complete the code exchange with AniList. Please try again later.",
    viewer:"The Companion could not reach or verify your AniList profile. No new session was saved.",
    session:"The Companion could not save your session. Please start a new sign-in.",
    limited:"AniList's request limit was reached. Wait a minute before signing in again.",
    unavailable:"Could not verify your AniList profile. Please retry."
  }[auth];
  try{
    notice("AniPresence · Loading your collection…");
    try{device=await api("cloud/accounts");}catch(error){if(error.status!==401)throw error;device=null;}
    if(device){
      const p=device.accounts.find(p=>p.uid===device.active);
      if(!p?.connected){showPairing();notice("Reconnect this AniList account or switch profiles.");return;}
      if(code&&confirm(`Link the paired desktop to ${p.username} for shared positions and import preferences if this profile is new? Both AniList identities must match.`))
        await api("link",{code,confirm:true});
      if(cache.has(device.active)){display(cache.get(device.active));await render();notice("Refreshing AniList…");}
    }else if(code)await api("pair",{code});
    await loadState();await render();
    if(!state.synced_at){try{await anilist.refresh();await loadState();await render();}catch(error){notice(error.message);}}
    if(message)notice(message);
  }catch(error){
    if(run.signal.aborted&&error.status!==401)return;
    if(!state)showPairing();
    notice(message||(!device&&error.status===401&&!code?"":error.message));
  }
  if("serviceWorker"in navigator)navigator.serviceWorker.register("/sw.js").catch(()=>{});
}
window.addEventListener("offline",()=>notice("Offline · reconnect to sync changes."));
window.addEventListener("online",()=>notice("Online · sync AniList to refresh."));
window.addEventListener("pageshow",event=>{if(event.persisted){reset();device=null;$("login").disabled=false;start();}});
if(sessionStorage.getItem("ap-login")){
  sessionStorage.removeItem("ap-login");
  channel?.postMessage("changed");
}
start();
