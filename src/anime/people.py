"""Paginated, attributed AniList character / production credits."""
from .anilist import AniListClient

LANGUAGES = ("JAPANESE", "ENGLISH", "KOREAN", "CHINESE", "FRENCH", "GERMAN", "SPANISH", "ITALIAN", "PORTUGUESE")


def credits(identity, section="characters", page=1, language="JAPANESE", *, bilingual=False):
    """Fetch one page. Cinema requests both casts together for in-place switches."""
    if section not in {"characters", "staff"} or language not in LANGUAGES:
        raise ValueError("Invalid credit filter")
    variables = {"id": int(identity), "page": max(1, int(page))}
    arguments = "$id:Int,$page:Int"
    sort = "RELEVANCE,ID"
    voices = ""
    if section == "characters":
        sort = "ROLE,RELEVANCE,ID"
        if bilingual:
            voices = """
                Japanese: voiceActors(language:JAPANESE,sort:RELEVANCE) { id name { full native } }
                English: voiceActors(language:ENGLISH,sort:RELEVANCE) { id name { full native } }
            """
        else:
            arguments += ",$language:StaffLanguage"
            variables["language"] = language
            voices = "voiceActors(language:$language,sort:RELEVANCE) { id name { full } languageV2 }"
    query = f"""
    query({arguments}) {{
        Media(id:$id,type:ANIME) {{
            {section}(page:$page,perPage:25,sort:[{sort}]) {{
                pageInfo {{ hasNextPage }}
                edges {{
                    role
                    node {{ id name {{ full native }} image {{ large medium }} }}
                    {voices}
                }}
            }}
        }}
    }}"""
    client = AniListClient()
    try:
        payload = (client._query(query, variables).get("Media") or {}).get(section) or {}
        return {"entries": payload.get("edges") or [], "more": bool((payload.get("pageInfo") or {}).get("hasNextPage"))}
    finally:
        client._session.close()
