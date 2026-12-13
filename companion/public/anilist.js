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
  let credential = null;
  async function query(document, variables = {}, token = "") {
    const response = await fetch("https://graphql.anilist.co", { method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify({ query: document, variables }), signal: AbortSignal.timeout(25000) });
    if (response.status === 429) throw new Error("AniList rate limit reached. Try again shortly.");
    if ([401, 403].includes(response.status)) {
      credential = null;
      throw new Error("AniList could not authorize this device. Reconnect AniList on desktop, then pair again.");
    }
    if (!response.ok) throw new Error("AniList is unavailable. Please retry shortly.");
    const body = await response.json();
    if (body.errors?.length || !body.data) throw new Error("AniList rejected the request. Reconnect your AniList account if it has expired.");
    return body.data;
  }
  async function authorize() {
    if (credential) return credential;
    const candidate = await api("credentials");
    const { Viewer } = await query("query { Viewer { id name } }", {}, candidate.token);
    if (Viewer?.id !== candidate.user_id || Viewer.name.toLowerCase() !== candidate.account.toLowerCase())
      throw new Error("Companion account mismatch. Reconnect and pair this device again.");
    credential = candidate;
    return credential;
  }
  async function library(auth) {
    const data = await query(`query ($id:Int) { MediaListCollection(userId:$id,type:ANIME) {
      lists { entries { status progress score(format:POINT_100) media { ${FIELDS} } } } } }`, { id: auth.user_id }, auth.token);
    const entries = new Map();
    for (const list of data.MediaListCollection?.lists || []) for (const entry of list.entries || [])
      if (entry.media) entries.set(entry.media.id, { ...mediaEntry(entry.media), status: entry.status, progress: entry.progress, score: entry.score });
    return [...entries.values()];
  }
  async function locked(work) {
    const auth = await authorize(), { lease } = await api("sync/begin", {});
    try { return await work(auth, lease); }
    finally { await api("sync/release", { lease }).catch(() => {}); }
  }
  return {
    forget() { credential = null; },
    async search(search) {
      const data = await query(`query($search:String!) {
        Page(page:1,perPage:30) { media(type:ANIME,isAdult:false,search:$search,sort:SEARCH_MATCH) { ${FIELDS} } }
      }`,{search:search.slice(0,120)});
      return (data.Page?.media || []).map(mediaEntry);
    },
    async refresh() {
      return locked(async (auth, lease) => {
        const entries = await library(auth);
        await api("library", { lease, library: entries });
        return entries;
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
