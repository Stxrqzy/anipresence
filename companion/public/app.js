import { createAniList } from "./anilist.js";
const $=id=>document.getElementById(id);
const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;};
let state=null,page="library",generation=0,discovery=[],season=["WINTER","SPRING","SUMMER","FALL"][Math.floor(new Date().getMonth()/3)],year=new Date().getFullYear(),mode="season",discoverPage=1,hasNext=false;
const genres=["Action","Adventure","Comedy","Drama","Fantasy","Horror","Mystery","Romance","Sci-Fi","Slice of Life","Sports","Supernatural","Thriller"];
function notice(message){$("notice").textContent=message||"";const detail=$("detail-notice");if(detail&&$("details").open)detail.textContent=message||"";}
let device=null, scope=new AbortController(), switching=false;
const channel=typeof BroadcastChannel==="function"?new BroadcastChannel("ap-profile"):null;
if(channel)channel.onmessage=()=>{if(!switching)start();};
async function api(path,data){
  const session=scope;
  const headers=data===undefined?{}:{"Content-Type":"application/json"};
  if(device)headers["X-AP-Profile"]=`${device.active||"none"}:${device.revision}`;
  const response=await fetch("/api/"+path,{credentials:"same-origin",method:data===undefined?"GET":"POST",
    headers,signal:session.signal,body:data===undefined?undefined:JSON.stringify(data)});
  const result=await response.json();
  session.signal.throwIfAborted();
  if(!response.ok){
    if(!switching && path!=="paired/accounts" && (response.status===401 ||
       (response.status===409 && result.error?.includes("paired account changed"))))start();
    const error=new Error(result.error||"Request failed");error.status=response.status;throw error;
  }
  return result;
}
function button(caption,action,cls){const b=node("button",caption,cls);b.addEventListener("click",async()=>{
  const run=scope;b.disabled=true;try{await action();}catch(error){if(run===scope)notice(error.message);}finally{b.disabled=false;}});return b;}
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
function showPairing(){$("pairing").hidden=false;if(device?.active){$("account").hidden=false;$("account").textContent="Accounts";}}
const initial=name=>node("span",name.slice(0,1).toUpperCase(),"initial");
function display(snapshot){
  state=snapshot;
  document.body.classList.add("signed");
  $("pairing").hidden=true;$("app").hidden=false;$("nav").hidden=false;$("refresh").hidden=false;
  $("account").hidden=false;$("account").replaceChildren(initial(state.account),node("span",state.account+" ▾"));
  applyTheme();$("sync-time").textContent=state.synced_at?`Synced ${new Date(state.synced_at*1000).toLocaleString()}`:"Sync AniList for the latest changes";
}
async function loadState(){
  const snapshot=await api("state"),profile=device?.accounts.find(p=>p.id===device.active);
  if(!profile || snapshot.user_id!==profile.user_id || snapshot.account!==profile.username)throw new Error("Account changed. Reload this tab.");
  display(snapshot);
}
function applyTheme(){document.body.classList.toggle("oled",state?.preferences.theme==="oled");document.body.classList.toggle("light",state?.preferences.theme==="light"||(state?.preferences.theme==="system"&&matchMedia("(prefers-color-scheme: light)").matches));}
function pairingCode(text){
  const value=text.trim();
  if(/^[a-f0-9]{64}$/.test(value))return value;
  let url;
  try{url=new URL(value);}catch{}
  if(url?.origin!==location.origin || url.pathname!=="/" || !/^#pair=[a-f0-9]{64}$/.test(url.hash))
    throw new Error("Paste a pairing link from this Companion's desktop settings.");
  return url.hash.slice(6);
}
function pairForm(){
  const form=$("pair-form").content.firstElementChild.cloneNode(true),input=form.querySelector("input");
  form.onsubmit=event=>{
    event.preventDefault();
    try{const code=pairingCode(input.value);input.value="";change("add",code);}
    catch(error){form.querySelector(".form-error").textContent=error.message;}
  };
  return form;
}
$("first-pair").append(pairForm());
async function addAccount(code){
  const candidate=await api("paired/claim",{code});
  const viewer=await anilist.verify(candidate);
  await api("paired/add",{ticket:candidate.ticket,user_id:viewer.id});
}
async function change(action,id){
  if(switching)return;
  switching=true;
  reset();notice(action==="add"?"Verifying your AniList account…":"Updating paired accounts…");
  let message="";
  try{
    const mutate=async()=>{
      if(action==="add"){
        device=await api("paired/accounts");
        await addAccount(id);
      }else await api(action==="revoke"?"revoke":"paired/"+action,{id});
    };
    if(navigator.locks)await navigator.locks.request("ap-pairing",mutate);else await mutate();
    channel?.postMessage("changed");
    if(action==="add")message="Account paired. Use the account menu to switch or add another.";
  }catch(error){message=error.message;}
  finally{switching=false;}
  await start(message);
}
function accounts(manage=false){
  const box=$("profiles");box.replaceChildren();
  $("accounts").querySelector("h2").textContent=manage?"Manage accounts":"Accounts";
  for(const p of device.accounts){
    const selected=p.id===device.active;
    const b=button("",()=>selected?$("accounts").close():change("switch",p.id));
    const label=node("span",p.username,"profile-name");
    label.append(node("span",selected?"✓ Active account":"Switch account","muted"));
    b.append(initial(p.username),label);
    b.setAttribute("aria-current",String(selected));box.append(b);
    if(manage)box.append(button("Remove "+p.username,()=>change("remove",p.id),"remove"));
  }
  box.append(button("Pair another account",()=>{
    $("accounts").querySelector("h2").textContent="Pair another account";
    box.replaceChildren(pairForm(),node("span","Your other accounts stay paired. Pairing the same account renews it.","muted"),
      button("Back to accounts",()=>accounts()));
    box.querySelector("input").focus();
  },"primary"));
  box.append(button(manage?"Done":"Manage accounts",()=>accounts(!manage)));
  if(manage)box.append(node("span","Removing an account only signs it out of this browser.","muted"),
    button("Sign out of all accounts",()=>{if(confirm("Sign out of all paired accounts in this browser?"))return change("logout-all");},"remove"));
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
  const run=scope;
  try{const result=await api("preferences",{preferences:prefs,version:state.version});Object.assign(state,result);applyTheme();}
  catch(error){if(error.status===409 && run===scope)await loadState();throw error;}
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
  {
    const editor=node("div",undefined,"editor");
    const status=select([["CURRENT","Watching"],["PLANNING","Plan to watch"],["COMPLETED","Completed"],
      ["PAUSED","Paused"],["DROPPED","Dropped"],["REPEATING","Rewatching"]],saved?.status||"PLANNING",()=>{},"List status");
    const number=(value,max)=>{const box=node("input");box.type="number";box.min=0;box.max=max;box.value=value||0;return box;};
    const progress=number(entry.progress,entry.episodes||10000),rating=number(entry.score,100);
    for(const [label,control] of [["Status",status],["Episodes watched",progress],["Score / 100 · 0 clears",rating]]){
      const wrap=node("label",label);wrap.append(control);editor.append(wrap);
    }
    editor.append(button(saved?"Save to AniList":"Add to AniList",async()=>{
      const {result,warning}=await anilist.entry({id:entry.anilist_id,progress:progress.valueAsNumber,status:status.value,
        score:rating.valueAsNumber,was:saved});
      if(saved)Object.assign(saved,result);else state.library.push({...entry,...result});
      $("details").close();await render();notice(warning||"Saved to AniList.");
    },"primary"));host.append(editor);
  }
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
  panel.append(button("Save preferences",async()=>{await savePreferences(prefs);notice("Preferences synced across paired devices.");},"primary"));
  panel.append(button("Reset feedback",async()=>{prefs.feedback={};await savePreferences(prefs);notice("Recommendation feedback reset.");}));
  const notifications=node("div",undefined,"panel");notifications.append(node("h2","Airing reminders"),node("p","Get reminders while this companion is open. Your browser must support notifications; background push is not enabled.","muted"));
  notifications.append(button("Enable reminders",async()=>{
    if(!("Notification"in window))throw new Error("Notifications are not supported in this browser.");
    const run=scope;
    if(await Notification.requestPermission()!=="granted")throw new Error("Notification permission was not granted.");
    run.signal.throwIfAborted();
    prefs.notifications=true;await savePreferences(prefs);notice("Reminders enabled while the companion is open.");
  }));
  notifications.append(button("Disable reminders",async()=>{prefs.notifications=false;await savePreferences(prefs);notice("Reminders disabled.");}));
  const devices=node("div",undefined,"panel");devices.append(node("h2","Your connection"),node("p",`Paired with ${state.account}. Credentials are encrypted on Cloudflare; this paired browser contacts AniList directly. Signing out removes this device's session.`,"muted"));
  const stats=node("p","","muted");
  devices.append(stats,button("Manage accounts",()=>accounts(true)),button("Sign out of this account",()=>change("remove",device.active)));
  anilist.viewer().then(viewer=>{
    if(!stats.isConnected || viewer.id!==state?.user_id)return;
    const data=viewer.statistics?.anime;
    if(data)stats.textContent=`${data.count} anime · ${data.episodesWatched} episodes · ${data.minutesWatched} minutes on AniList · Mean score ${data.meanScore}`;
  }).catch(error=>{if(stats.isConnected)stats.textContent=error.message;});
  devices.append(button("Disconnect all devices & delete cloud data",async()=>{
    if(!confirm(`Remove all paired sessions and cloud data for ${state.account}? Your AniList library is kept.`))return;
    await change("revoke");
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
  $("content").append(devices,panel,notifications,continuity);
}
$("close-details").onclick=()=>$("details").close();
$("refresh").onclick=async()=>{$("refresh").disabled=true;const run=scope;try{await anilist.refresh();run.signal.throwIfAborted();await loadState();await render();notice("AniList is up to date.");}catch(error){if(run===scope)notice(error.message);}finally{$("refresh").disabled=false;}};
for(const b of document.querySelectorAll("nav button"))b.onclick=()=>{page=b.dataset.page;render();};
const notified=new Set();
setInterval(()=>{if(!state?.preferences.notifications||!("Notification"in window)||Notification.permission!=="granted")return;
  for(const e of state.library){const id=`${e.anilist_id}:${e.next_episode}`;if(e.airing_at*1000<=Date.now()&&e.airing_at*1000>Date.now()-300000&&!notified.has(id)){
    notified.add(id);new Notification(e.title,{body:`Episode ${e.next_episode} is scheduled to air now.`,icon:"/icon.png"});}}},60000);
async function start(message=""){
  reset();device=null;
  const run=scope;
  try{
    notice("AniPresence · Loading your collection…");
    device=await api("paired/accounts");
    if(!device.active){showPairing();notice(message);return;}
    await loadState();await render();
    if(!state.synced_at){await anilist.refresh();run.signal.throwIfAborted();await loadState();await render();}
    if(message)notice(message);
  }catch(error){
    if(run.signal.aborted)return;
    if(!state)showPairing();
    notice(error.message);
  }
}
function openLink(){
  const code=new URLSearchParams(location.hash.slice(1)).get("pair");
  history.replaceState(null,"",location.pathname);
  if(code!==null)return change("add",code);
  return start();
}
window.addEventListener("hashchange",openLink);
window.addEventListener("offline",()=>notice("Offline · reconnect to sync changes."));
window.addEventListener("online",()=>notice("Online · sync AniList to refresh."));
window.addEventListener("pageshow",event=>{if(event.persisted)start();});
document.addEventListener("visibilitychange",async()=>{
  if(document.hidden||switching||!device)return;
  try{if((await api("paired/accounts")).revision!==device.revision)start();}catch{}
});
if("serviceWorker"in navigator)navigator.serviceWorker.register("/sw.js").catch(()=>{});
openLink();
