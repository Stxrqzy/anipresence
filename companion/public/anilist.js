// AniList is contacted from the paired device. Cloudflare stores the encrypted
// credential and serializes companion writes, but never proxies these requests.
const FIELDS = `id type title { english romaji native } coverImage { large } bannerImage episodes genres meanScore format seasonYear
  status studios(isMain:true) { nodes { name } } trailer { id site } nextAiringEpisode { episode airingAt }`;

export function mediaEntry(media) {
  if (media.type !== undefined && media.type !== "ANIME") throw new Error("Expected anime metadata.");
  const trailer = media.trailer || {}, valid = /^[\w-]{1,80}$/.test(trailer.id || "");
  return { anilist_id: media.id, media_type: "ANIME", title: media.title?.english || media.title?.romaji || media.title?.native || "Unknown",
    cover: media.coverImage?.large || "", banner_url: media.bannerImage || "", episodes: media.episodes,
    genres: media.genres || [], mean_score: media.meanScore, format: media.format, season_year: media.seasonYear,
    studios: media.studios?.nodes?.map(s => s.name) || [], media_status: media.status,
    airing_at: media.nextAiringEpisode?.airingAt, next_episode: media.nextAiringEpisode?.episode,
    trailer_url: valid && trailer.site === "youtube" ? `https://www.youtube.com/watch?v=${trailer.id}` :
      valid && trailer.site === "dailymotion" ? `https://www.dailymotion.com/video/${trailer.id}` : "" };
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

export function createAniList(api) {
  let credential = null, scope = new AbortController();
  async function query(document, variables = {}, token = "") {
    const run=scope;
    const response = await fetch("https://graphql.anilist.co", { method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify({ query: document, variables }), redirect:"error",credentials:"omit",
      signal: AbortSignal.any([run.signal,AbortSignal.timeout(25000)]) });
    run.signal.throwIfAborted();
    if (response.status === 429) throw new Error("AniList rate limit reached. Try again shortly.");
    const body = await response.json().catch(()=>null);
    run.signal.throwIfAborted();
    if ([401, 403].includes(response.status) || body?.errors?.some(e=>/invalid token|unauthenticated/i.test(e.message))) {
      credential = null;
      throw new Error("AniList could not authorize this device. Reconnect AniList on desktop, then pair again.");
    }
    if (!response.ok) throw new Error("AniList is unavailable. Please retry shortly.");
    if (!body?.data || body.errors?.length) throw new Error("AniList rejected the request. Reconnect your AniList account if it has expired.");
    return body.data;
  }
  async function verify(candidate) {
    const { Viewer } = await query(`query { Viewer { id name avatar { medium }
      statistics { anime { count episodesWatched minutesWatched meanScore } } } }`, {}, candidate.token);
    if (!Number.isSafeInteger(Viewer?.id) || Viewer.id !== candidate.user_id || Viewer.name.toLowerCase() !== candidate.account.toLowerCase())
      throw new Error("Companion account mismatch. Reconnect and pair this device again.");
    return Viewer;
  }
  async function authorize() {
    if (credential) return credential;
    const run=scope,candidate=await api("credentials");
    run.signal.throwIfAborted();
    const viewer=await verify(candidate);
    run.signal.throwIfAborted();
    credential = {...candidate,viewer};
    return credential;
  }
  async function library(auth) {
    const data = await query(`query ($id:Int) { MediaListCollection(userId:$id,type:ANIME) {
      lists { entries { status progress score(format:POINT_100) updatedAt media { ${FIELDS} } } } } }`, { id: auth.user_id }, auth.token);
    if (!data.MediaListCollection?.lists) throw new Error("AniList library unavailable.");
    const entries = new Map();
    for (const list of data.MediaListCollection?.lists || []) for (const entry of list.entries || [])
      if (entry.media) entries.set(entry.media.id, { ...mediaEntry(entry.media), status: entry.status, progress: entry.progress, score: entry.score, updated:entry.updatedAt });
    return [...entries.values()];
  }
  async function locked(work) {
    const run=scope,auth = await authorize();
    run.signal.throwIfAborted();
    const { lease } = await api("sync/begin", {});
    try {
      run.signal.throwIfAborted();
      return await work(auth, lease,run.signal);
    } finally {
      if (!run.signal.aborted) await api("sync/release", { lease }).catch(() => {});
      run.signal.throwIfAborted();
    }
  }
  return {
    forget() { scope.abort();scope=new AbortController();credential = null; },
    verify,
    async viewer() { return (await authorize()).viewer; },
    async search(search) {
      const data = await query(`query($search:String!) {
        Page(page:1,perPage:30) { media(type:ANIME,isAdult:false,search:$search,sort:SEARCH_MATCH) { ${FIELDS} } }
      }`,{search:search.slice(0,120)});
      return (data.Page?.media || []).map(mediaEntry);
    },
    async refresh() {
      return locked(async (auth, lease, signal) => {
        const entries = await library(auth);
        signal.throwIfAborted();
        await api("library", { lease, library: entries });
        return entries;
      });
    },
    async entry(input) {
      if (!Number.isSafeInteger(input.id) || input.id<=0 || !Number.isInteger(input.progress) || input.progress<0 ||
          input.progress>10000 || !Number.isInteger(input.score) || input.score<0 || input.score>100)
        throw new Error("Check the episode count and rating.");
      return locked(async (auth,lease,signal)=>{
        const remote=await query(`query($id:Int!){Viewer{id} Media(id:$id,type:ANIME){
          episodes mediaListEntry { status progress score(format:POINT_100) updatedAt }}}`,{id:input.id},auth.token);
        if (remote.Viewer?.id!==auth.user_id) throw new Error("Account changed. Pair this account again.");
        if (!remote.Media || (remote.Media.episodes && input.progress>remote.Media.episodes))
          throw new Error("Check the episode count.");
        const old=remote.Media.mediaListEntry,was=input.was;
        if (!!old!==!!was || (old && (old.progress!==was.progress || old.status!==was.status ||
            old.score!==was.score || (was.updated!=null && old.updatedAt!==was.updated))))
          throw new Error("This entry changed on AniList. Sync before editing.");
        const vars={id:input.id,progress:input.progress,status:input.status};
        if (old?.score!==input.score) vars.score=input.score;
        signal.throwIfAborted();
        await api("sync/check",{lease});
        signal.throwIfAborted();
        const {SaveMediaListEntry:saved}=await query(`mutation($id:Int!,$progress:Int!,$status:MediaListStatus!,$score:Int){
          SaveMediaListEntry(mediaId:$id,progress:$progress,status:$status,scoreRaw:$score){
            userId mediaId progress status score(format:POINT_100) updatedAt }}`,vars,auth.token);
        if (saved?.userId!==auth.user_id || saved.mediaId!==input.id || saved.progress!==input.progress || saved.status!==input.status)
          throw new Error("Update not confirmed. Sync before retrying.");
        let warning="";
        try {
          const entries=await library(auth);
          signal.throwIfAborted();
          await api("library",{lease,library:entries});
        } catch {warning="Saved to AniList. Sync again to refresh the paired library.";}
        return {result:{status:saved.status,score:saved.score,progress:saved.progress,updated:saved.updatedAt},warning};
      });
    },
    async progress(input) {
      if (!Number.isSafeInteger(input.progress) || input.progress < 0 || input.progress > 10000)
        throw new Error("Enter a valid episode count.");
      return locked(async (auth, lease) => {
        const data = await query(`query ($id:Int) { Media(id:$id,type:ANIME) { episodes mediaListEntry { progress status } } }`, { id: input.id }, auth.token);
        if (!data.Media) throw new Error("Anime not found.");
        const previous = data.Media.mediaListEntry || { progress: 0, status: "CURRENT" };
        if (previous.progress !== input.expected) throw new Error("AniList progress changed. Refresh your library first.");
        if (data.Media.episodes && input.progress > data.Media.episodes) throw new Error("Progress exceeds the episode count.");
        const status = input.progress === previous.progress ? previous.status :
          data.Media.episodes && input.progress === data.Media.episodes ? "COMPLETED" : previous.status === "REPEATING" ? "REPEATING" : "CURRENT";
        const result = await query(`mutation ($id:Int,$progress:Int,$status:MediaListStatus) {
          SaveMediaListEntry(mediaId:$id,progress:$progress,status:$status) { progress status }
        }`, { id: input.id, progress: input.progress, status }, auth.token);
        if (result.SaveMediaListEntry?.progress !== input.progress) throw new Error("AniList did not confirm the update. Refresh before retrying.");
        let warning = "";
        const confirmed = result.SaveMediaListEntry;
        try {
          const entries = await library(auth);
          await api("library", { lease, library: entries });
        } catch {
          // The mutation is confirmed; never misreport it as an unsaved edit.
          warning = "Progress saved to AniList. Refresh to update the cloud library.";
        }
        return { ...confirmed, warning };
      });
    },
    async discover(season, year, page, mode, state) {
      const data = await query(`query ($season:MediaSeason,$year:Int,$page:Int) {
        Page(page:$page,perPage:40) { pageInfo { hasNextPage } media(type:ANIME,season:$season,seasonYear:$year,isAdult:false,sort:POPULARITY_DESC) { ${FIELDS} } }
      }`, { season, year, page });
      let entries = (data.Page?.media || []).map(mediaEntry);
      if (mode === "personal") entries = rank(entries, state.library, state.preferences);
      return { entries, hasNextPage: !!data.Page?.pageInfo?.hasNextPage };
    },
  };
}
