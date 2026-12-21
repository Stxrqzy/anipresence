"""Public AniList catalogue queries; no invented streaming availability."""
from .anilist import AniListClient
import time
import threading
import json
import copy
from collections import OrderedDict
from ..core.media_identity import media_id

_studio_cache = {}
_studio_lock = threading.Lock()
_query_cache = OrderedDict()
_query_lock = threading.Lock()


def _cached(key):
    with _query_lock:
        value=_query_cache.get(key)
        if value and time.monotonic()-value[0]<600:
            _query_cache.move_to_end(key)
            return copy.deepcopy(value[1])
        _query_cache.pop(key,None)


def _remember(key,result):
    with _query_lock:
        _query_cache[key]=(time.monotonic(),copy.deepcopy(result))
        while len(_query_cache)>48:_query_cache.popitem(last=False)
    return result


def studio_media_ids(client, name):
    key = name.casefold()
    with _studio_lock:
        cached = _studio_cache.get(key)
        if cached and time.monotonic()-cached[0] < 900:
            return cached[1]
    data = client._query("query ($search: String) { Page(perPage: 10) { studios(search: $search) { id name } } }",
                        {"search": name})
    studios = (data.get("Page") or {}).get("studios") or []
    studio = next((s for s in studios if s["name"].casefold() == key), None)
    if not studio:
        if len(studios) == 1:
            studio = studios[0]
        else:
            names = ", ".join(s["name"] for s in studios)
            raise ValueError("Choose an exact studio name" + (f": {names}" if names else ". No studios found."))
    ids = []
    page = 1
    while True:
        data = client._query("""query ($id: Int, $page: Int) {
            Studio(id: $id) { media(page: $page, perPage: 50, isMain: true) {
                pageInfo { hasNextPage } nodes { id } } } }""", {"id": studio["id"], "page": page})
        media = (data.get("Studio") or {}).get("media") or {}
        ids.extend(item["id"] for item in media.get("nodes") or [])
        if not (media.get("pageInfo") or {}).get("hasNextPage"): break
        page += 1
    with _studio_lock:
        if len(_studio_cache) >= 32: _studio_cache.pop(next(iter(_studio_cache)))
        _studio_cache[key] = (time.monotonic(), ids)
    return ids

QUERY = """
query ($page: Int, $search: String, $sort: [MediaSort], $genre: String,
       $tag: String, $year: Int, $season: MediaSeason, $format: MediaFormat,
       $status: MediaStatus, $country: CountryCode, $score: Int, $adult: Boolean) {
  Page(page: $page, perPage: 40) {
    pageInfo { total hasNextPage currentPage }
    media(type: ANIME, search: $search, sort: $sort, genre: $genre, tag: $tag,
          seasonYear: $year, season: $season, format: $format, status: $status,
          countryOfOrigin: $country, averageScore_greater: $score, isAdult: $adult) {
      id idMal type countryOfOrigin title { english romaji native } isAdult synonyms coverImage { extraLarge large }
      episodes duration meanScore genres seasonYear season startDate { year month day } siteUrl format status bannerImage description(asHtml:false) popularity source
      studios(isMain:true) { nodes { name } } tags { name isAdult isMediaSpoiler }
      trailer { id site } nextAiringEpisode { episode airingAt }
    }
  }
}
"""


def poster_metadata(identity, hide_adult=True):
    """Fetch only the public fields absent from list and related-title rows."""
    from .details import plain_description, trailer_url
    if type(identity) is not int or not 0 < identity < 2**31:
        raise ValueError("Expected an AniList ID")
    client = AniListClient(timeout=5)
    try:
        data = client._query("""query ($id: Int!) {
          Media(id: $id, type: ANIME) {
            id isAdult description(asHtml: false) meanScore genres trailer { id site }
          }
        }""", {"id": identity}, _retry=False)
        media = data.get("Media") or {}
        if media.get("id") != identity or (hide_adult and media.get("isAdult")):
            return {}
        return {"description": plain_description((media.get("description") or "")[:4096]),
                "mean_score": media.get("meanScore"), "genres": (media.get("genres") or [])[:16],
                "trailer_url": trailer_url(media.get("trailer"))}
    finally:
        client._session.close()


def catalogue(filters, page=1):
    if filters.get("media_type", "ANIME") != "ANIME":
        raise ValueError("The catalogue supports anime only")
    key=("catalogue",json.dumps(filters,sort_keys=True),page)
    cached=_cached(key)
    if cached is not None:return cached
    return _remember(key,_catalogue(filters,page))


def airing_schedule(start,end,page=1,hide_adult=True):
    from .details import entry_from_media
    key=("schedule",start,end,page,hide_adult)
    cached=_cached(key)
    if cached is not None:return cached
    client=AniListClient()
    try:
        data=client._query("""query ($start:Int,$end:Int,$page:Int) {
          Page(page:$page,perPage:40) {
            pageInfo { hasNextPage }
            airingSchedules(airingAt_greater:$start,airingAt_lesser:$end,sort:TIME) {
              episode airingAt media { id idMal isAdult title { english romaji native }
              coverImage { large } bannerImage episodes genres format seasonYear startDate { year month day } meanScore description(asHtml:false)
              studios(isMain:true) { nodes { name } } trailer { id site } }
            }
          }
        }""",{"start":int(start),"end":int(end),"page":page}).get("Page") or {}
        rows=[dict(entry_from_media(e["media"]),is_adult=bool(e["media"].get("isAdult")),
                   airing_at=e["airingAt"],next_episode=e["episode"],
                   suggestion_reason=time.strftime("%a %d %b · %H:%M",time.localtime(e["airingAt"]))+f" · Episode {e['episode']}")
              for e in data.get("airingSchedules") or [] if e.get("media") and not (hide_adult and e["media"].get("isAdult"))]
        return _remember(key,{"entries":rows,**(data.get("pageInfo") or {}),
                              "note":"Weekly airing schedule · Times shown in your local timezone."})
    finally:client._session.close()


def _catalogue(filters, page=1):
    if filters.get("media_type", "ANIME") != "ANIME":
        raise ValueError("The catalogue supports anime only")
    client = AniListClient()
    try:
        variables = {key: value for key, value in filters.items()
                     if key in ("search", "sort", "genre", "tag", "year", "season", "format", "status", "country", "score", "adult")
                     and value is not None and value != ""}
        variables["page"] = page
        query = QUERY
        extra = []
        arguments = []
        for key, graphql in (("episodes_max", "episodes_lesser"),):
            if filters.get(key) is not None:
                variables[key] = max(1, min(100000, int(filters[key])+1))
                extra.append(f"${key}: Int"); arguments.append(f"{graphql}: ${key}")
        if filters.get("exclude_genres"):
            variables["exclude_genres"] = list(filters["exclude_genres"])[:20]
            extra.append("$exclude_genres: [String]"); arguments.append("genre_not_in: $exclude_genres")
        if extra:
            query = query.replace("$page: Int,", ", ".join(extra)+", $page: Int,")
            query = query.replace("media(type: ANIME,", "media("+", ".join(arguments)+", type: ANIME,")
        if filters.get("studio"):
            variables["ids"] = studio_media_ids(client, filters["studio"])
            if not variables["ids"]:
                return {"entries": [], "total": 0, "hasNextPage": False}
            query = query.replace("$page: Int,", "$ids: [Int], $page: Int,").replace("type: ANIME,", "id_in: $ids, type: ANIME,")
        data = client._query(query, variables).get("Page") or {}
        from .details import entry_from_media
        rows = []
        for media in data.get("media") or []:
            if media.get("type", "ANIME") != "ANIME":
                continue
            rows.append(dict(entry_from_media(media),url=media.get("siteUrl") or "",library_section="",status="",
                             country=media.get("countryOfOrigin"),is_adult=bool(media.get("isAdult"))))
        return {"entries": rows, **(data.get("pageInfo") or {})}
    finally:
        client._session.close()


def recommendation_seeds(library):
    eligible=[e for e in library if media_id(e) and
               (e.get("library_section") in ("Watching","Completed") or e.get("status") in ("CURRENT","COMPLETED","REPEATING"))
               and (not e.get("score") or e["score"]>=60)]
    eligible.sort(key=lambda e:(e.get("score") or 0,e.get("progress") or 0,e.get("mean_score") or 0),reverse=True)
    return list(dict.fromkeys(media_id(e) for e in eligible))[:4]


def recommendations(library, hide_adult=True, preferences=None):
    """One bounded public query, seeded by the user's watched/watching titles."""
    from .details import entry_from_media
    seeds=recommendation_seeds(library)
    from .taste import rank_candidates
    preferences=preferences or {}
    if not seeds:
        result=catalogue({"adult":False if hide_adult else None,"sort":["POPULARITY_DESC"]})
        return dict(result,entries=rank_candidates(result["entries"],library,preferences),hasNextPage=False,
                    note="Explore popular picks. Rate anime or choose favorite genres to shape your recommendations.")
    excluded={media_id(e) for e in library if media_id(e)}
    key=("recommendations",tuple(seeds),json.dumps(library,sort_keys=True),hide_adult,json.dumps(preferences,sort_keys=True))
    cached=_cached(key)
    if cached is not None:return cached
    fields="""id idMal type isAdult title { english romaji native } coverImage { extraLarge large }
               episodes duration meanScore genres seasonYear startDate { year month day } format tags { name isAdult isMediaSpoiler }
               popularity source status studios(isMain:true) { nodes { name } } bannerImage
               description(asHtml:false) trailer { id site }"""
    query="query ("+", ".join(f"$id{i}: Int" for i in range(len(seeds)))+") {"
    for i in range(len(seeds)):
        query+=f"""seed{i}: Media(id: $id{i}, type: ANIME) {{
          title {{ english romaji }} recommendations(perPage: 12, sort: RATING_DESC) {{
          nodes {{ rating mediaRecommendation {{ {fields} }} }} }} }}"""
    query+="}"
    client=AniListClient()
    try:
        response=client._query(query,{f"id{i}":identity for i,identity in enumerate(seeds)})
        candidates={}
        for i in range(len(seeds)):
            seed=response.get(f"seed{i}") or {}
            title=seed.get("title") or {}
            reason=title.get("english") or title.get("romaji") or "your library"
            for node in (seed.get("recommendations") or {}).get("nodes") or []:
                media=node.get("mediaRecommendation") or {}
                identity=media.get("id")
                if not identity or identity in excluded or media.get("type")!="ANIME" or (hide_adult and media.get("isAdult")):continue
                row=candidates.setdefault(identity,dict(entry_from_media(media),is_adult=bool(media.get("isAdult")),
                                                          recommendation_weight=0,reasons=[]))
                row["recommendation_weight"]+=max(1,node.get("rating") or 0)
                if reason not in row["reasons"]:row["reasons"].append(reason)
        entries=sorted(candidates.values(),key=lambda e:(len(e["reasons"]),e["recommendation_weight"]),reverse=True)[:40]
        for row in entries:row["taste_reasons"]=["Because you watch "+", ".join(row.pop("reasons"))]
        entries=rank_candidates(entries,library,preferences)
        result={"entries":entries,"hasNextPage":False,"note":"Ranked using your ratings, dropped anime, genre preferences and feedback. Already-listed titles are excluded."}
        return _remember(key,result)
    finally:
        client._session.close()
