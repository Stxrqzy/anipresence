"""Ephemeral, explicitly requested developer inspection on the authenticated bridge."""
import copy
import hmac
import secrets
import time
from urllib.parse import urlunsplit

from anipresence_sdk.builder import FIELDS, READS
from anipresence_sdk.runtime import safe_url
from anipresence_sdk.snapshots import fixture
from anipresence_sdk.validation import canonical, selector, version
from ..browser.extension import valid_tab_key


class ExtensionDeveloper:
    TTL = 60

    def __init__(self, controller, *, clock=time.monotonic):
        self.controller = controller
        self.clock = clock
        self.request = None
        self._key = secrets.token_bytes(32)

    def _binding(self, runtime, tab, payload):
        # Pin repeated previews to the exact selected document (including SPA
        # URL changes) without disclosing query strings to Studio.
        data = [self.controller.integrations.scope, runtime.plan_id, tab, payload["documentID"], payload["url"]]
        return hmac.digest(self._key, canonical(data), "sha256").hex()

    def _target(self, runtime, tab, binding):
        payload = self._targets(runtime).get(tab)
        if not payload or binding is not None and binding != self._binding(runtime, tab, payload):
            raise ValueError("Page changed or expired. Find matching tabs again.")
        return payload

    def _runtime(self, identity, plan, generation, *, refresh=True):
        ctrl = self.controller
        if (generation != ctrl._account_generation or ctrl.stop_event.is_set()
                or ctrl.privacy.active() or not ctrl.cfg.data.detection_enabled):
            raise ValueError("Developer inspection requires the current account outside Incognito")
        if refresh:
            ctrl.integrations.checked = 0
            ctrl.integrations.refresh(ctrl.active_anilist_account, playback_active=ctrl._current is not None)
        runtime = ctrl.integrations.sdk.get(identity)
        if (not ctrl.integrations.preferences.get("developer") or not runtime or runtime.plan_id != plan):
            raise ValueError("Import and enable this exact project in Development mode before inspection")
        return runtime

    def _targets(self, runtime):
        targets = {}
        for tab, payload in self.controller.extension.live_tabs(ttl=15):
            url = safe_url(payload.get("url"), runtime.domains)
            document = payload.get("documentID")
            data = payload.get("extensionData", {})
            data = data.get(runtime.manifest["id"], {}) if isinstance(data, dict) else {}
            if (url and valid_tab_key(tab)
                    and isinstance(document, str) and 1 <= len(document) <= 128 and isinstance(data, dict)
                    and data.get("plan") == runtime.plan_id and data.get("scope") == self.controller.integrations.scope):
                targets[tab] = payload
        return targets

    def targets(self, identity, plan, generation):
        with self.controller._history_lock:
            runtime = self._runtime(identity, plan, generation)
            return [{"tab": tab, "url": urlunsplit(safe_url(payload["url"], runtime.domains)._replace(query="", fragment="")),
                     "identity": identity, "plan": plan, "generation": generation, "scope": self.controller.integrations.scope,
                     "title": str(payload.get("title", ""))[:200], "binding": self._binding(runtime, tab, payload)}
                    for tab, payload in self._targets(runtime).items()]

    def capture(self, identity, plan, tab, generation, *, binding=None):
        with self.controller._history_lock:
            runtime = self._runtime(identity, plan, generation)
            payload = self._target(runtime, tab, binding)
            context = dict(payload["extensionData"][identity], url=payload["url"], title=payload.get("title", ""))
            receipt = {"scope": self.controller.integrations.scope, "generation": generation,
                       "identity": identity, "plan": plan, "tab": tab, "binding": self._binding(runtime, tab, payload)}
        return dict(receipt, fixture=fixture(runtime, context))

    def valid_capture(self, capture, *, refresh=True):
        with self.controller._history_lock:
            try:
                runtime = self._runtime(capture["identity"], capture["plan"], capture["generation"], refresh=refresh)
                self._target(runtime, capture["tab"], capture["binding"])
                return capture["scope"] == self.controller.integrations.scope
            except (ValueError, KeyError, TypeError):
                return False

    def start_picker(self, identity, plan, tab, generation, *, binding=None, field="title", attribute="text"):
        with self.controller._history_lock:
            runtime = self._runtime(identity, plan, generation)
            if "document.read" not in runtime.capabilities:
                raise ValueError("Element picking requires the document.read permission")
            if field not in FIELDS or attribute not in READS or field == "players" and attribute != "text":
                raise ValueError("Unsupported field or attribute")
            if field == "players" and "player.read" not in runtime.capabilities:
                raise ValueError("Video selection requires player.read")
            payload = self._target(runtime, tab, binding)
            if field == "players" or attribute != "text":
                worker = self.controller.extension.diagnostics()["version"]
                try:
                    supported = min(version(worker), version(payload.get("readerVersion"))) >= (2, 2, 0)
                except ValueError:
                    supported = False
                if not supported:
                    raise ValueError("Video and attribute picks need Bridge 2.2.0 or newer. Reload Bridge and refresh this tab.")
            self.request = {
                "id": secrets.token_hex(16), "identity": identity, "plan": plan,
                "scope": self.controller.integrations.scope, "generation": generation,
                "tab": tab, "document": payload["documentID"], "url": payload["url"],
                "binding": self._binding(runtime, tab, payload), "field": field, "attribute": attribute,
                "expires": self.clock()+self.TTL, "result": None}
            return self.request["id"]

    def _current(self, *, refresh=True):
        request = self.request
        if not request:
            return None
        try:
            runtime = self._runtime(request["identity"], request["plan"], request["generation"], refresh=refresh)
            payload = self._targets(runtime).get(request["tab"])
            if (self.clock() >= request["expires"] or request["scope"] != self.controller.integrations.scope
                    or not payload or payload["documentID"] != request["document"] or payload["url"] != request["url"]):
                raise ValueError("Developer page session changed")
        except ValueError:
            self.request = None
            return None
        return request

    def actions(self):
        with self.controller._history_lock:
            request = self._current()
            if not request or request["result"] is not None:
                return []
            return [{key: request[key] for key in ("id", "identity", "plan", "scope", "tab", "document", "url",
                                                   "field", "attribute")} |
                    {"ttl": max(1, int((request["expires"]-self.clock())*1000))}]

    def accept(self, body):
        with self.controller._history_lock:
            request = self._current()
            if (not request or not isinstance(body, dict) or request["result"] is not None
                    or any(body.get(key) != request[key] for key in ("id", "tab", "document", "url"))):
                raise ValueError("Developer authorization expired or the browser document changed")
            if body.get("status") == "cancelled":
                request["result"] = {"status": "cancelled"}
            elif body.get("status") == "picked":
                chosen = selector(body.get("selector"))
                if (not isinstance(body.get("text"), str) or len(body["text"]) > 4096
                        or type(body.get("matches")) is not int or not 1 <= body["matches"] <= 8):
                    raise ValueError("Invalid bounded element selection")
                picked = {"status": "picked", "selector": chosen, "text": body["text"], "matches": body["matches"]}
                if request["field"] == "players":
                    player_id = body.get("player_id")
                    if not isinstance(player_id, str) or not 1 <= len(player_id) <= 100 or body["text"]:
                        raise ValueError("Expected a video selection")
                    picked["player_id"] = player_id
                elif request["attribute"] != "text" and body.get("attribute") != request["attribute"]:
                    raise ValueError("Update Bridge and pick the requested attribute again")
                request["result"] = picked
            else:
                raise ValueError("Invalid developer result")
            return {"status": "accepted"}

    def result(self, identity, *, refresh=True):
        with self.controller._history_lock:
            request = self._current(refresh=refresh)
            if not request or request["id"] != identity:
                return {"status": "expired"}
            result = copy.deepcopy(request["result"] or {"status": "waiting"})
            if result["status"] == "picked":
                result.update({key: request[key] for key in ("identity", "plan", "scope", "generation",
                                                            "tab", "binding", "field", "attribute")})
            return result

    def cancel(self, identity=None):
        with self.controller._history_lock:
            if identity is None or self.request and self.request["id"] == identity:
                self.request = None
