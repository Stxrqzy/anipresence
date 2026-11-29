"""Paginated, attributed AniList character / production credits."""
from .anilist import AniListClient

LANGUAGES = ("JAPANESE", "ENGLISH", "KOREAN", "CHINESE", "FRENCH", "GERMAN", "SPANISH", "ITALIAN", "PORTUGUESE")


def credits(identity, section="characters", page=1, language="JAPANESE"):
    if section not in {"characters", "staff"} or language not in LANGUAGES:
        raise ValueError("Invalid credit filter")
    connection = ("""characters(page:$page,perPage:25,sort:[ROLE,RELEVANCE,ID]) {
        pageInfo { hasNextPage } edges { role node { id name { full native } }
        voiceActors(language:$language,sort:RELEVANCE) { id name { full } languageV2 } } }"""
                  if section == "characters" else
                  """staff(page:$page,perPage:25,sort:[RELEVANCE,ID]) {
        pageInfo { hasNextPage } edges { role node { id name { full native } } } }""")
    query = "query($id:Int,$page:Int" + (",$language:StaffLanguage" if section == "characters" else "") + "){Media(id:$id){" + connection + "}}"
    variables = {"id": int(identity), "page": max(1, int(page))}
    if section == "characters":
        variables["language"] = language
    client = AniListClient()
    try:
        payload = (client._query(query, variables).get("Media") or {}).get(section) or {}
        return {"entries": payload.get("edges") or [], "more": bool((payload.get("pageInfo") or {}).get("hasNextPage"))}
    finally:
        client._session.close()
