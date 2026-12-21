"""MyAnimeList v2. Only exact catalogue IDs are accepted for list updates."""
import re
import secrets
import time
from urllib.parse import urlencode

import requests

from .anilist import AniListClient
from .oauth import BrowserLogin

REDIRECT_URI = "http://127.0.0.1:8795/callback"
API = "https://api.myanimelist.net/v2"
AUTH = "https://myanimelist.net/v1/oauth2"
STATUSES = {"watching": "Watching", "completed": "Completed", "on_hold": "On hold",
            "dropped": "Dropped", "plan_to_watch": "Plan to watch"}


class MALError(ValueError):
    """Safe, user-facing errors. Response bodies and request URLs stay private."""


class NoMatch(MALError):
    """No safe mapping exists for this title."""


def valid_id(value):
    return type(value) is int and 0 < value < 2**31


def valid_client(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[a-zA-Z0-9]{32}", value))


def resolve_id(anilist_id, known=None):
    if valid_id(known):
        return known
    if valid_id(anilist_id):
        client = AniListClient()
        try:
            row = client._query("query($id:Int){Media(id:$id,type:ANIME){id idMal}}",
                                {"id": anilist_id}).get("Media") or {}
            if row.get("id") == anilist_id and valid_id(row.get("idMal")):
                return row["idMal"]
        finally:
            client._session.close()
    raise NoMatch("This anime has no verified MyAnimeList match.")


def _request(method, url, **kwargs):
    try:
        with requests.request(method, url, timeout=(6, 15), allow_redirects=False, **kwargs) as response:
            if response.status_code == 401:
                raise PermissionError()
            if response.status_code == 429:
                raise MALError("MyAnimeList is busy. Try again in a few minutes.")
            if response.status_code != 200:
                raise MALError(f"MyAnimeList declined the request ({response.status_code}).")
            data = response.json()
    except MALError:
        raise
    except (requests.RequestException, ValueError):
        raise MALError("Could not reach MyAnimeList. Try again later.") from None
    if not isinstance(data, dict) or data.get("error"):
        raise MALError("MyAnimeList returned an invalid response.")
    return data


def poster(client_id, identity):
    if not valid_client(client_id) or not valid_id(identity):
        return ""
    data = _request("GET", f"{API}/anime/{identity}", headers={"X-MAL-CLIENT-ID": client_id},
                    params={"fields": "main_picture"})
    picture = data.get("main_picture") or {}
    url = picture.get("large") or picture.get("medium") or ""
    return url if data.get("id") == identity and valid_picture(url) else ""


def valid_picture(url):
    return isinstance(url, str) and bool(re.fullmatch(
        r"https://cdn\.myanimelist\.net/images/anime/\d+/\d+[a-zA-Z]*\.(?:jpg|jpeg|png|webp)", url))


def tokens(client_id, **form):
    try:
        data = _request("POST", AUTH + "/token", data=dict(form, client_id=client_id))
    except PermissionError:
        raise MALError("Please reconnect MyAnimeList with your desktop client ID.") from None
    if not all(isinstance(data.get(k), str) and data[k] for k in ("access_token", "refresh_token")):
        raise MALError("MyAnimeList did not return login credentials. Reconnect to try again.")
    return dict(client_id=client_id, access_token=data["access_token"], refresh_token=data["refresh_token"],
                expires_at=time.time() + int(data.get("expires_in") or 3600))


class MALLogin(BrowserLogin):
    provider = "MyAnimeList"

    def __init__(self, client_id, complete, port=8795, timeout=180):
        if not valid_client(client_id):
            raise MALError("Enter your 32-character MyAnimeList client ID.")
        super().__init__(client_id, complete, port, timeout, "code")
        # MyAnimeList supports the plain PKCE method for native applications.
        self._client_secret = secrets.token_urlsafe(64)
        self.url = AUTH + "/authorize?" + urlencode(dict(
            response_type="code", client_id=client_id, state=self.state, redirect_uri=self.redirect_uri,
            code_challenge=self._client_secret, code_challenge_method="plain"))

    def _verify(self):
        session = tokens(self.client_id, grant_type="authorization_code", code=self.result["code"],
                         redirect_uri=self.redirect_uri, code_verifier=self._client_secret)
        if self.cancelled.is_set():
            return
        viewer = _request("GET", API + "/users/@me", headers={"Authorization": "Bearer " + session["access_token"]})
        if not valid_id(viewer.get("id")) or not viewer.get("name"):
            raise MALError("Could not verify the MyAnimeList account.")
        return {"session": dict(session, id=viewer["id"], name=viewer["name"], enabled=False)}


class MALClient:
    def __init__(self, session, guard, save):
        self.session, self.guard, self.save = dict(session), guard, save
        self.verified = False

    def _refresh(self):
        self.guard()
        renewed = tokens(self.session["client_id"], grant_type="refresh_token",
                         refresh_token=self.session["refresh_token"])
        self.session.update(renewed)
        self.verified = False
        self.save(renewed)

    def request(self, method, path, **kwargs):
        if self.session["expires_at"] <= time.time() + 60:
            self._refresh()
        for attempt in range(2):
            if method == "PATCH" and not self.verified:
                self.verify()
            self.guard()
            try:
                return _request(method, API + path, headers={
                    "Authorization": "Bearer " + self.session["access_token"]}, **kwargs)
            except PermissionError:
                if attempt:
                    raise MALError("Reconnect MyAnimeList to continue.") from None
                self._refresh()

    def verify(self):
        if self.request("GET", "/users/@me").get("id") != self.session["id"]:
            raise MALError("The MyAnimeList account changed. Reconnect it in Settings.")
        self.verified = True

    def library(self, hide_adult):
        result = {}
        offset = 0
        while True:
            page = self.request("GET", "/users/@me/animelist", params={
                "fields": "list_status,num_episodes,nsfw",
                "sort": "list_updated_at",
                "limit": 500, "offset": offset, "nsfw": "false" if hide_adult else "true"})
            rows = page["data"]
            for row in rows:
                node = row["node"]
                if hide_adult and node.get("nsfw") in ("gray", "black"):
                    continue
                if valid_id(node.get("id")):
                    result[node["id"]] = self._row(node, row["list_status"])
            if not (page.get("paging") or {}).get("next"):
                return result
            if not rows or offset >= 50000:
                raise MALError("MyAnimeList returned incomplete pages. Try refreshing.")
            offset += len(rows)

    @staticmethod
    def _progress(status):
        # The v2 list example and the AnimeListStatus schema use different names.
        value = status.get("num_episodes_watched", status.get("num_watched_episodes"))
        if status.get("status") not in STATUSES or type(value) is not int or value < 0:
            raise MALError("MyAnimeList returned incomplete progress. Refresh and try again.")
        return value

    @classmethod
    def _row(cls, node, status):
        progress = cls._progress(status) if status is not None else 0
        status = status or {}
        return dict(id=node["id"], title=node["title"], total=node.get("num_episodes") or 0,
                    status=status.get("status") or "", progress=progress,
                    rewatch=bool(status.get("is_rewatching")), updated=status.get("updated_at"))

    def anime(self, identity):
        if not valid_id(identity):
            raise MALError("Missing MyAnimeList ID.")
        data = self.request("GET", f"/anime/{identity}", params={
            "fields": "my_list_status,num_episodes"})
        if data.get("id") != identity:
            raise MALError("MyAnimeList returned a different anime.")
        return self._row(data, data.get("my_list_status"))

    def update(self, row, status, progress):
        if (not valid_id(row["id"]) or status not in STATUSES or type(progress) is not int or progress < 0
                or row["total"] and progress > row["total"]):
            raise MALError("Check the episode count and list status.")
        result = self.request("PATCH", f"/anime/{row['id']}/my_list_status",
                              data={"status": status, "num_watched_episodes": progress})
        if result.get("status") != status or self._progress(result) != progress:
            raise MALError("MyAnimeList returned different progress. Refresh your list before retrying.")
        return dict(row, status=status, progress=progress, updated=result.get("updated_at"))
