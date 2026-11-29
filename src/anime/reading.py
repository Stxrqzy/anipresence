"""AniList manga/novel queries. Call from background workers only."""
from .anilist import AniListClient, AniListError
from .details import entry_from_media

FIELDS = """id type title { english romaji native } synonyms
    coverImage { extraLarge large } bannerImage description(asHtml:false)
    chapters volumes format countryOfOrigin status genres meanScore isAdult
    startDate { year month day } endDate { year month day }
    staff(perPage:20) { edges { role node { id name { full } } } }
    relations { edges { relationType node { id type isAdult title { english romaji native }
        coverImage { large } format } } }"""
LIST_FIELDS = "id progress progressVolumes status score(format:POINT_100) updatedAt"
STATUSES = {"CURRENT", "PLANNING", "COMPLETED", "PAUSED", "DROPPED", "REPEATING"}


def reading_entry(raw):
    entry = entry_from_media(raw)
    entry.update(media_type="MANGA", chapters=raw.get("chapters"), volumes=raw.get("volumes"),
                 country=raw.get("countryOfOrigin"), is_adult=bool(raw.get("isAdult")),
                 start_date=raw.get("startDate") or {}, end_date=raw.get("endDate") or {},
                 authors=[{"name": e["node"]["name"]["full"], "role": e["role"]}
                          for e in (raw.get("staff") or {}).get("edges") or []],
                 related=[dict(entry_from_media(e["node"]), media_type=e["node"]["type"],
                               relation=e["relationType"], is_adult=bool(e["node"].get("isAdult")))
                          for e in (raw.get("relations") or {}).get("edges") or []])
    return entry


class ReadingClient(AniListClient):
    def details(self, identity):
        raw = self._query("query($id:Int){Media(id:$id,type:MANGA){" + FIELDS + "}}",
                          {"id": int(identity)}).get("Media")
        if not raw:
            raise AniListError("Reading title not found")
        return reading_entry(raw)

    def catalogue(self, search="", page=1, hide_adult=True):
        data = self._query("query($search:String,$page:Int,$adult:Boolean) { "
                           "Page(page:$page,perPage:30) { pageInfo { hasNextPage } "
                           "media(type:MANGA,search:$search,isAdult:$adult,sort:POPULARITY_DESC) { "
                           + FIELDS + " } } }",
                           {"search": search.strip() or None, "page": max(1, int(page)),
                            "adult": False if hide_adult else None})
        result = data.get("Page") or {}
        return {"entries": [reading_entry(m) for m in result.get("media") or []],
                "more": bool((result.get("pageInfo") or {}).get("hasNextPage"))}

    def library_page(self, account, page=1):
        if self._access_token:
            viewer = self.fetch_viewer()
            if viewer["name"].casefold() != account.casefold():
                raise AniListError("Connected token belongs to a different reading account")
            user_id = viewer["id"]
        else:
            user = self._query("query($name:String){User(name:$name){id}}", {"name": account}).get("User") or {}
            user_id = user.get("id")
        if not user_id:
            raise AniListError("Reading account not found")
        data = self._query("query($user:Int,$page:Int){Page(page:$page,perPage:50){pageInfo{hasNextPage}"
                           "mediaList(userId:$user,type:MANGA,sort:UPDATED_TIME_DESC) { " + LIST_FIELDS
                           + " media { " + FIELDS + " } } } }", {"user": user_id, "page": page})
        result = data.get("Page")
        if not isinstance(result, dict) or not isinstance(result.get("mediaList"), list):
            raise AniListError("Incomplete reading library response")
        entries = []
        for item in result["mediaList"]:
            if not item.get("media"):
                continue
            entry = reading_entry(item["media"])
            entry.update(progress=item.get("progress") or 0, progress_volumes=item.get("progressVolumes") or 0,
                         list_status=item.get("status"), score=item.get("score") or 0,
                         remote_updated=item.get("updatedAt") or 0)
            entries.append(entry)
        return {"entries": entries, "more": bool((result.get("pageInfo") or {}).get("hasNextPage"))}

    def sync_reading(self, identity, intent, account, current=lambda: True):
        """Re-read before mutation. Refuse changed remote snapshots instead of overwriting them."""
        viewer = self.fetch_viewer()
        if viewer["name"].casefold() != account.casefold() or not current():
            raise AniListError("Reading account changed; sync deferred")
        raw = self._query("query($id:Int){Media(id:$id,type:MANGA){chapters volumes mediaListEntry{"
                          + LIST_FIELDS + "}}}", {"id": int(identity)}).get("Media")
        if not raw:
            raise AniListError("Reading title not found")
        remote = raw.get("mediaListEntry") or {}
        desired = {k: intent[k] for k in ("progress", "progressVolumes", "status") if k in intent}
        if not desired:
            return remote
        for field, total in (("progress", "chapters"), ("progressVolumes", "volumes")):
            if field in desired and (type(desired[field]) is not int or desired[field] < 0
                                     or (raw.get(total) and desired[field] > raw[total])):
                raise AniListError("Reading progress is outside the known range")
        if "status" in desired and desired["status"] not in STATUSES:
            raise AniListError("Invalid reading status")
        if all(remote.get(k, 0) == v for k, v in desired.items()):
            return remote
        expected = intent.get("expected") or {}
        if any(remote.get(k, 0) != expected.get(k, 0)
               for k in ("progress", "progressVolumes", "updatedAt")):
            raise AniListError("AniList progress changed externally. Refresh and review before syncing.")
        if not current():
            raise AniListError("Reading account changed; sync deferred")
        # Only send selected fields: a chapter-only edit must not overwrite volume progress.
        variables = {"mediaId": int(identity), **desired}
        declarations = ["$mediaId:Int"]
        for key in desired:
            declarations.append(f"${key}:" + ("MediaListStatus" if key == "status" else "Int"))
        query = "mutation(" + ",".join(declarations) + "){SaveMediaListEntry("
        query += ",".join(f"{k}:${k}" for k in variables) + "){" + LIST_FIELDS + "}}"
        result = self._query(query, variables).get("SaveMediaListEntry") or {}
        if any(result.get(k) != v for k, v in desired.items()):
            raise AniListError("AniList did not confirm reading progress")
        return result
