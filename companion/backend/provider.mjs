// Shared by the Worker and the optional Node service. Only these operations
// cross the service boundary; URLs and GraphQL documents are never inputs.
export const fields = `id type title { english romaji native } coverImage { large } bannerImage episodes genres meanScore format seasonYear
  status studios(isMain:true) { nodes { name } } trailer { id site } nextAiringEpisode { episode airingAt }`;
const documents = {
  viewer: "query { Viewer { id name avatar { medium } } }",
  library: `query ($id:Int!) {
    Viewer { id name avatar { medium } statistics { anime { count episodesWatched minutesWatched meanScore } } }
    MediaListCollection(userId:$id,type:ANIME) {
      lists { entries { status progress score(format:POINT_100) updatedAt media { ${fields} } } }
    }
  }`,
  entry: `query($id:Int!){Viewer{id} Media(id:$id,type:ANIME){
    episodes mediaListEntry { status progress score(format:POINT_100) updatedAt }}}`,
  save: `mutation($id:Int!,$progress:Int!,$status:MediaListStatus!,$score:Int){
    SaveMediaListEntry(mediaId:$id,progress:$progress,status:$status,scoreRaw:$score){
      userId mediaId progress status score(format:POINT_100) updatedAt }}`
};

export function httpsOrigin(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" && url.origin === value;
  } catch { return false; }
}

export function graphql(query, variables, token, send = fetch) {
  return send("https://graphql.anilist.co", {
    method:"POST", redirect:"manual", signal:AbortSignal.timeout(20000),
    headers:{"Content-Type":"application/json", Accept:"application/json",
      "User-Agent":"AniPresence/4.1.2 (Cloud Companion 2.0)",
      ...(token ? {Authorization:`Bearer ${token}`} : {})},
    body:JSON.stringify({query,variables})
  });
}

export async function perform(env, {operation, code, token, variables = {}}, send = fetch) {
  if (operation === "exchange") {
    if (typeof code !== "string" || !code || code.length > 4096) return {status:400};
    const response = await send("https://anilist.co/api/v2/oauth/token", {
      // workerd supports manual/follow only. Never resend secrets on redirects.
      method:"POST", redirect:"manual", signal:AbortSignal.timeout(15000),
      headers:{"Content-Type":"application/json",Accept:"application/json"},
      body:JSON.stringify({grant_type:"authorization_code",client_id:env.ANILIST_CLIENT_ID,
        client_secret:env.ANILIST_CLIENT_SECRET,redirect_uri:env.COMPANION_ORIGIN+"/api/cloud/callback",code})
    });
    if (!response.ok) return {status:response.status};
    const {access_token,expires_in} = await response.json();
    return {status:200,data:{access_token,expires_in}};
  }
  if (typeof operation !== "string" || !Object.hasOwn(documents,operation) ||
      typeof token !== "string" || !token || /[\r\n]/.test(token)) return {status:400};
  const response = await graphql(documents[operation],variables,token,send);
  // Only an actual AniList authentication failure should revoke a profile.
  if (response.status === 401 || response.status === 429) return {status:response.status};
  if (!response.ok && ![400,403].includes(response.status)) return {status:502};
  const result = await response.json().catch(()=>null);
  if (result?.errors?.some(e=>e.status===401 || /invalid token|unauthenticated/i.test(e.message)))
    return {status:401};
  if (!response.ok || !result?.data || result.errors?.length) return {status:502};
  return {status:200,data:result.data};
}
