"""Account-scoped privacy policy shared by capture, persistence and outbound services.

Only preferences/expiration are durable. No private media identity is persisted.
Epoch tickets prevent work queued before a transition from being published later.
"""
import threading
import time
import weakref
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from .private_store import account_key

PROTECTIONS = {
    "presence": "Hide Discord presence",
    "sync": "Pause anime and reading synchronization",
    "history": "Exclude activity history",
    "statistics": "Exclude measured statistics",
    "cloud": "Pause cloud companion synchronization",
    "notifications": "Suppress activity notifications",
    "detection": "Disable detection entirely",
}
DEFAULTS = {key: key != "detection" for key in PROTECTIONS}
_services = weakref.WeakValueDictionary()
_lock = threading.RLock()
_outbound = ContextVar("privacy_outbound", default=None)


@contextmanager
def outbound_context(service, epoch, capability):
    token = _outbound.set((service, epoch, capability))
    try:
        check_outbound()
        yield
    finally:
        _outbound.reset(token)


def check_outbound():
    context = _outbound.get()
    if context and (context[0].epoch != context[1] or context[0].blocked(context[2])):
        raise ValueError("Privacy state changed; outbound work cancelled.")


def service_for(path):
    with _lock:
        return _services.get(str(Path(path).resolve().parent))


def blocked(path, account, capability):
    service = service_for(path)
    return bool(service and service.blocked(capability, account))


def quiet_logs():
    with _lock:
        return any(s.blocked("history") for s in list(_services.values()))


def token_ticket(token):
    with _lock:
        for service in list(_services.values()):
            if token and token in [service.cfg.data.anilist_access_token, *service.cfg.data.anilist_sessions.values()]:
                return service, service.epoch if token == service.cfg.data.anilist_access_token else -1
    return None


def ticket_valid(ticket, capability):
    return not ticket or (ticket[0].epoch == ticket[1] and not ticket[0].blocked(capability))


def cloud_allowed(token):
    check_outbound()
    with _lock:
        for service in list(_services.values()):
            for session in service.cfg.data.companion_sessions.values():
                if token and session.get("token") == token and service.blocked("cloud"):
                    return False
    return True


class Privacy:
    def __init__(self, cfg, path, account):
        self.cfg, self.path, self.account = cfg, Path(path), account
        self.lock = threading.RLock()
        self.epoch = 0
        self.transient = {}
        self.session_seen = False
        self.idle_since = None
        with _lock:
            _services[str(self.path.resolve().parent)] = self

    def profile(self, account=None):
        key = account_key(self.account if account is None else account)
        saved = self.cfg.data.incognito_profiles.get(key, {})
        if not isinstance(saved, dict):
            saved = {}
        profile = dict(saved, **self.transient.get(key, {}))
        rules = profile.get("rules")
        profile["rules"] = {name: rules.get(name, default) if isinstance(rules, dict)
                           and type(rules.get(name, default)) is bool else default for name, default in DEFAULTS.items()}
        return profile

    def active(self, account=None):
        return bool(self.profile(account).get("enabled"))

    def blocked(self, capability, account=None):
        profile = self.profile(account)
        rules = profile.get("rules") or DEFAULTS
        return bool(profile.get("enabled") and rules.get(capability, DEFAULTS.get(capability, False)))

    def configure(self, enabled, rules=None, duration="manual", minutes=30):
        if duration not in {"manual", "session", "application", "timed"}:
            raise ValueError("Unknown Incognito duration")
        if type(minutes) is not int or not 1 <= minutes <= 1440:
            raise ValueError("Choose 1–1440 minutes")
        rules = dict(DEFAULTS if rules is None else rules)
        if set(rules) != set(DEFAULTS) or any(type(v) is not bool for v in rules.values()):
            raise ValueError("Invalid Incognito protections")
        key = account_key(self.account)
        profile = {"enabled": bool(enabled), "rules": rules, "duration": duration,
                   "expires": time.time()+minutes*60 if enabled and duration == "timed" else 0,
                   "resume_guard": bool(enabled and rules["sync"] or self.profile().get("resume_guard"))}
        # App/session lifetimes never re-enable on the next process launch.
        saved = dict(profile, enabled=bool(enabled and duration not in {"application", "session"}))
        profiles = dict(self.cfg.data.incognito_profiles); profiles[key] = saved
        with self.lock:
            self.cfg.set(incognito_profiles=profiles)
            self.transient[key] = profile
            self.epoch += 1
            self.session_seen = duration == "session"; self.idle_since = None

    def switch(self, account):
        with self.lock:
            self.account = account; self.epoch += 1
            self.session_seen = False; self.idle_since = None

    def consume_resume_guard(self):
        """Clear a non-media restart marker after binding it to a memory-only session."""
        if self.active():
            return
        key = account_key(self.account)
        with self.lock:
            profiles = dict(self.cfg.data.incognito_profiles)
            profiles[key] = dict(profiles.get(key, {}), resume_guard=False)
            self.cfg.set(incognito_profiles=profiles)
            if key in self.transient:
                self.transient[key]["resume_guard"] = False

    def expired(self, has_session, now=None):
        now = time.time() if now is None else now
        profile = self.profile()
        if not profile.get("enabled"):
            return False
        if profile.get("expires") and now >= profile["expires"]:
            return True
        if has_session:
            self.session_seen = True; self.idle_since = None
        elif self.session_seen:
            self.idle_since = self.idle_since or now
        return profile.get("duration") == "session" and self.idle_since is not None and now-self.idle_since >= 30

    def description(self):
        if not self.active():
            return "Incognito is off"
        rules = [label for key, label in PROTECTIONS.items() if self.blocked(key)]
        return "Incognito active\n"+"\n".join(rules)
