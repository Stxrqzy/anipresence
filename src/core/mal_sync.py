"""Profile-bound MyAnimeList login, list changes and measured playback progress."""
import secrets
import threading
import time
from datetime import datetime

from ..anime.mal import MALClient, MALError, NoMatch, resolve_id
from .private_store import account_key


def _remote_change(row, observed):
    if not row["status"]:
        return False
    try:
        stamp = datetime.fromisoformat(row["updated"])
        return stamp.tzinfo is None or stamp.timestamp() >= observed
    except (ValueError, TypeError, OverflowError, OSError):
        return True


class MALSync:
    def __init__(self, controller):
        self.owner = controller
        self.cfg = controller.cfg
        # Switches, playback and pending writes must observe the same profile.
        # Network requests always run outside this lock.
        self.lock = controller._history_lock
        self.busy = False
        self.last_episode = None
        self.retry_at = {}

    def key(self):
        return account_key(self.owner.active_anilist_account)

    def session(self):
        return self.cfg.data.mal_sessions.get(self.key()) or {}

    def binding(self):
        return (self.key(), self.owner._account_generation, self.owner.privacy.epoch, self.session().get("link"))

    def _save(self, key, data):
        sessions = dict(self.cfg.data.mal_sessions)
        if data:
            sessions[key] = data
        else:
            sessions.pop(key, None)
        self.cfg.set(mal_sessions=sessions)

    def connect(self, binding, session):
        with self.lock:
            if binding != self.binding() or self.owner.privacy.blocked("sync"):
                raise MALError("Profile changed. Start login again.")
            self._save(self.key(), dict(session, link=secrets.token_hex(12), enabled=False, pending={}))

    def disconnect(self, account):
        with self.lock:
            key = account_key(account)
            if key in self.cfg.data.mal_sessions:
                self._save(key, None)

    def enable(self, enabled):
        with self.lock:
            if self.session():
                self._save(self.key(), dict(self.session(), enabled=enabled))
                self.retry_at.pop(self.session()["link"], None)

    def automatic(self):
        return (bool(self.session().get("enabled")) and self.cfg.data.detection_enabled
                and not self.owner._manual and not self.owner.privacy.blocked("sync"))

    def enqueue(self, media, episode, started):
        with self.lock:
            if not self.automatic() or (media.episodes and episode > media.episodes):
                return
            session = self.session()
            marker = (session["link"], media.id, episode, started)
            if marker == self.last_episode:
                return
            pending = dict(session.get("pending", {}))
            key = str(media.id)
            if pending.get(key, {}).get("episode", 0) < episode:
                pending[key] = dict(episode=episode, mal_id=getattr(media, "mal_id", None),
                                    total=media.episodes, started=started, observed=time.time())
                self._save(self.key(), dict(session, pending=pending))
            self.last_episode = marker
        self.tick()

    def tick(self):
        session = self.session()
        if (self.automatic() and session.get("pending")
                and time.monotonic() >= self.retry_at.get(session["link"], 0)):
            self.submit("auto")

    def _check(self, binding, auto=False):
        if (binding != self.binding() or self.owner.stop_event.is_set() or self.owner.privacy.blocked("sync")
                or not binding[-1] or auto and not self.automatic()):
            raise MALError("Sync paused. Check your profile and Incognito settings.")

    def submit(self, action, **params):
        with self.lock:
            binding = self.binding()
            if self.busy or not binding[-1] or self.owner.privacy.blocked("sync"):
                return False
            self.busy = True
            threading.Thread(target=self._run, args=(binding, action, params),
                             name="myanimelist", daemon=True).start()
            return True

    def _run(self, binding, action, params):
        event = dict(binding=binding, action=action, request=params.get("request"))
        automatic = action == "auto"

        def guard():
            self._check(binding, automatic)

        def save_tokens(renewed):
            # Rotation invalidates the previous refresh token. Only update the
            # original login, even if another profile was selected mid-request.
            with self.lock:
                saved = self.cfg.data.mal_sessions.get(binding[0], {})
                if saved.get("link") == binding[-1]:
                    self._save(binding[0], dict(saved, **renewed))

        try:
            with self.lock:
                guard()
                client = MALClient(self.session(), guard, save_tokens)
            client.verify()
            if action == "library":
                event["rows"] = client.library(self.cfg.data.hide_adult_content)
                count = len(event["rows"])
                event["message"] = f"Loaded {count} {'title' if count == 1 else 'titles'} from MyAnimeList."
            elif action == "anime":
                guard()
                event["row"] = client.anime(resolve_id(params.get("anilist_id"), params.get("identity")))
            elif action == "edit":
                expected = params["expected"]
                row = client.anime(expected["id"])
                if any(row[k] != expected[k] for k in ("status", "progress", "updated", "rewatch")):
                    raise MALError("This entry changed on MyAnimeList. Refresh before saving.")
                event["row"] = client.update(row, params["status"], params["progress"])
                self._clear_matching(binding, row["id"])
                event["message"] = "Saved to MyAnimeList."
            elif action == "auto":
                event["message"] = self._flush(binding, client)
            with self.lock:
                guard()
                if automatic:
                    self.retry_at.pop(binding[-1], None)
        except Exception as exc:
            event["error"] = str(exc) if isinstance(exc, MALError) else "MyAnimeList sync failed. Please try again."
            if automatic:
                self.retry_at[binding[-1]] = time.monotonic() + 300
        finally:
            with self.lock:
                self.busy = False
            if binding == self.binding() and not self.owner.stop_event.is_set():
                self.owner.bridge.mal_status.emit(event)

    def _clear_matching(self, binding, mal_id):
        with self.lock:
            self._check(binding)
            session = self.session()
            pending = {k: v for k, v in session["pending"].items() if v["mal_id"] != mal_id}
            if pending != session["pending"]:
                self._save(binding[0], dict(session, pending=pending))

    def _corrected(self, key, job):
        correction = self.owner.watchlog.progress_edit(int(key))
        return correction and job["started"] <= correction["at"] and job["episode"] > correction["progress"]

    def _advance(self, binding, client, key, job):
        if self._corrected(key, job):
            return "Kept your corrected episode progress."
        try:
            identity = resolve_id(int(key), job["mal_id"])
        except NoMatch as exc:
            return str(exc)
        row = client.anime(identity)
        self._check(binding, True)
        episode, total = job["episode"], row["total"]
        if row["status"] not in ("", "watching", "plan_to_watch") or row["rewatch"] or row["progress"] >= episode:
            return
        if total and (episode > total or job["total"] and total != job["total"]):
            return "Episode counts differ. Review progress in your MAL list."
        if self._corrected(key, job) or _remote_change(row, job["observed"]):
            return "Progress changed since playback. Review your MAL list."
        client.update(row, "completed" if total == episode else "watching", episode)
        return f"Synced episode {episode} to MyAnimeList."

    def _flush(self, binding, client):
        message = "MyAnimeList progress checked."
        for key, job in list(client.session.get("pending", {}).items())[:20]:
            self._check(binding, True)
            message = self._advance(binding, client, key, job) or message
            with self.lock:
                self._check(binding, True)
                pending = dict(self.session()["pending"])
                if pending.get(key) == job:
                    del pending[key]
                    self._save(binding[0], dict(self.session(), pending=pending))
        return message
