"""Hosted companion pairing and bounded, account-scoped cloud synchronization."""
import json
from urllib.parse import urlsplit
import requests
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QDialog, QGridLayout, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QApplication
from .tasks import LatestTask
from .discover import taste_preferences
from ..anime.companion import viewer, library


def companion_request(base,path,token="",data=None):
    from ..core.privacy import cloud_allowed
    if not cloud_allowed(token):
        raise ValueError("Incognito pauses cloud companion communication.")
    url=urlsplit(base)
    if url.scheme!="https" or not url.hostname or url.username or url.password or url.query or url.fragment or url.path not in ("","/"):
        raise ValueError("Enter your deployed Cloudflare Worker's HTTPS origin, without a path.")
    response=requests.request("GET" if data is None else "POST",base.rstrip("/")+"/api/"+path,
                              headers={"Authorization":"Bearer "+token} if token else {},
                              json=data,timeout=25,allow_redirects=False)
    try:result=response.json()
    except ValueError:raise ValueError("The companion did not return a valid response.") from None
    if not isinstance(result,dict):raise ValueError("The companion did not return a valid response.")
    if not response.ok:raise ValueError(result.get("error") or "Companion request failed.")
    return result


def refresh_cloud_library(session):
    base,token=session["url"],session["token"]
    credentials=companion_request(base,"credentials",token)
    profile=viewer(credentials["token"],credentials["account"])
    if profile["id"]!=credentials["user_id"]:
        raise ValueError("Companion account mismatch. Reconnect this desktop.")
    lease=companion_request(base,"sync/begin",token,{})["lease"]
    try:
        entries=library(credentials["token"],profile["id"])
        companion_request(base,"library",token,{"lease":lease,"library":entries})
    finally:
        try:companion_request(base,"sync/release",token,{"lease":lease})
        except (ValueError,requests.RequestException):pass


class PlaybackHandoff(QDialog):
    """Explicit, versioned position sharing independent of watch history."""
    def __init__(self, panel):
        super().__init__(panel)
        self.setWindowTitle("Playback handoff")
        self.panel = panel
        self.ctrl = panel.owner.controller
        self.generation = self.ctrl._account_generation
        self.epoch = self.ctrl.privacy.epoch
        self.session = panel.session()
        self.account = panel.account()
        self.record = None
        self.task = LatestTask(self)
        self.task.completed.connect(self.received)
        body = QVBoxLayout(self)
        hint = QLabel("Share the current anime ID, episode, time and duration with paired devices for seven days.")
        hint.setWordWrap(True)
        body.addWidget(hint)
        self.notice = QLabel("Load the last shared position before making changes.")
        self.notice.setTextFormat(Qt.PlainText)
        self.notice.setWordWrap(True)
        body.addWidget(self.notice)
        grid = QGridLayout()
        self.actions = {}
        for i, (key, caption) in enumerate((("load", "Load handoff"), ("share", "Share position"),
                                            ("resume", "Resume here"), ("clear", "Clear handoff"))):
            button = QPushButton(caption)
            button.setAutoDefault(False)
            button.clicked.connect(lambda checked=False, op=key: self.run(op))
            button.setEnabled(key == "load")
            self.actions[key] = button
            grid.addWidget(button, i // 2, i % 2)
        body.addLayout(grid)
        self.resize(390, 210)
        panel.owner.bridge.privacy_changed.connect(self.reject)
        panel.owner.bridge.recent.connect(self.check_account)

    def check_account(self, *_):
        if (self.ctrl._account_generation != self.generation or self.ctrl.privacy.epoch != self.epoch
                or self.ctrl.privacy.active() or self.panel.account() != self.account
                or any(self.panel.session().get(k) != self.session.get(k) for k in ("url", "token"))):
            self.reject()
            return False
        return True

    def run(self, operation):
        if not self.check_account() or self.task.running:
            return
        ctrl, epoch, account, session = self.ctrl, self.epoch, self.account, self.session
        payload = None
        if operation != "load":
            if not self.record:
                return
            payload = {"version": self.record["version"], "position": None}
            if operation in ("resume", "share"):
                snapshot = ctrl.playback_snapshot()
                if not snapshot or snapshot["generation"] != self.generation:
                    self.notice.setText("Open a matched episode first.")
                    return
                current = snapshot["body"]
                try:
                    if operation == "resume":
                        point = self.record["position"]
                        if not point or any(point[k] != current[k] for k in ("media", "unit")):
                            raise ValueError("Open the shared episode in your browser before resuming.")
                        ctrl.request_player_action("seekTo", self.generation, dict(current, **point))
                        self.notice.setText("Resume requested in the matching player.")
                        return
                    payload["position"] = ctrl.handoff_position(self.generation, current["media"], current["unit"])
                except ValueError as exc:
                    self.notice.setText(str(exc))
                    return
        for button in self.actions.values():
            button.setEnabled(False)
        self.notice.setText("Contacting Companion…")

        def work():
            from ..core.continuity import validate_response
            from ..core.privacy import outbound_context
            with outbound_context(ctrl.privacy, epoch, "cloud"):
                return validate_response(companion_request(session["url"], "continuity", session["token"], payload), account)

        self.task.submit(epoch, work)

    def received(self, epoch, result):
        if not self.check_account() or epoch != self.epoch:
            return
        self.record = None if result.get("error") else result
        point = result.get("position")
        for key, button in self.actions.items():
            button.setEnabled(key == "load" or bool(self.record and (key == "share" or point)))
        if point:
            minutes, seconds = divmod(int(point["timestamp"]), 60)
            self.notice.setText(f"AniList #{point['media'].split(':')[-1]} · Episode {point['unit']} · {minutes}:{seconds:02}")
        else:
            self.notice.setText(result.get("error") or "No shared position.")


class CompanionPanel(QWidget):
    def __init__(self,window):
        super().__init__();self.owner=window;self.sequence=0;self.busy=False
        self.current_account=self.account();self._library_revision=None
        body=QVBoxLayout(self);body.setContentsMargins(0,0,0,0);body.setSpacing(12)
        description=QLabel("Connect the active AniList account, then choose Pair device. Open the private link in your browser. To add another account, switch profiles here and repeat in the same browser. Use the account menu on the website to switch.")
        description.setWordWrap(True);body.addWidget(description)
        self.url=QLineEdit(window.cfg.data.companion_url);self.url.setPlaceholderText("https://anipresence-companion.your-name.workers.dev")
        self.url.setAccessibleName("Cloudflare Worker URL");body.addWidget(self.url)
        row=QHBoxLayout();self.button_row=row;self.buttons=[]
        for title,slot in (("Connect",self.connect_cloud),("Pair device",self.pair),("Sync now",self.sync),("Disconnect desktop",self.disconnect)):
            button=QPushButton(title);button.clicked.connect(slot);row.addWidget(button);self.buttons.append(button)
        body.addLayout(row)
        self.message=QLabel("Connect the active AniList account, then create a one-time link for your phone.")
        self.message.setWordWrap(True);body.addWidget(self.message)
        self.link=QLineEdit();self.link.setReadOnly(True);self.link.setPlaceholderText("Your one-time pairing link appears here")
        self.link.setAccessibleName("One-time device pairing link");body.addWidget(self.link)
        copy=QPushButton("Copy pairing link");copy.clicked.connect(lambda:QApplication.clipboard().setText(self.link.text()));body.addWidget(copy)
        handoff = QPushButton("Playback handoff…")
        handoff.clicked.connect(self.open_handoff)
        body.addWidget(handoff)
        self.task=LatestTask(self);self.task.completed.connect(self.receive)
        self.timer=QTimer(self);self.timer.setInterval(90000);self.timer.timeout.connect(self.sync);self.timer.start()
        self.expiry=QTimer(self);self.expiry.setSingleShot(True);self.expiry.timeout.connect(self.link.clear)

    def open_handoff(self):
        if self.owner.controller.privacy.active() or not self.session().get("token"):
            self.message.setText("Connect this desktop and leave Incognito to share playback.")
            return
        dialog = PlaybackHandoff(self)
        dialog.exec()
        dialog.deleteLater()

    def account(self):return self.owner.controller.active_anilist_account.casefold()
    def account_changed(self):
        if self.current_account==self.account():return
        self.current_account=self.account();self.sequence+=1;self.busy=False
        self.task.cancel_pending();self.link.clear();self.expiry.stop();self._library_revision=None
        for button in self.buttons:button.setEnabled(True)
        self.message.setText("Connected to this account's companion." if self.session() else "Connect this account to pair devices.")

    def resizeEvent(self,event):
        self.button_row.setDirection(QHBoxLayout.TopToBottom if self.width()<520 else QHBoxLayout.LeftToRight)
        super().resizeEvent(event)
    def session(self):return dict(self.owner.cfg.data.companion_sessions.get(self.account()) or {})
    def save_session(self,account,value):
        sessions=dict(self.owner.cfg.data.companion_sessions)
        if value:sessions[account]=value
        else:sessions.pop(account,None)
        self.owner.cfg.set(companion_sessions=sessions)

    def local_preferences(self):
        prefs = taste_preferences(self.owner)
        shared = {k:prefs[k] for k in ("favorite_genres","avoid_genres","feedback","notifications") if k in prefs}
        if "feedback" in shared:
            shared["feedback"] = {key:{"vote":value.get("vote"),"genres":value.get("genres", [])}
                                  for key,value in shared["feedback"].items()}
        # The companion supports system mode. Keep the desktop clock local.
        theme = self.owner.cfg.data.theme
        return dict(shared,theme="system" if theme == "scheduled" else theme,
                    streaming_site=self.owner.cfg.data.streaming_site)

    def submit(self,operation,work):
        privacy = self.owner.controller.privacy
        if privacy.blocked("cloud"):
            self.message.setText("Cloud companion paused by Incognito.");return
        if self.busy:return
        self.busy=True;self.sequence+=1;self.message.setText("Connecting to companion…" if operation=="connect" else "Syncing companion…")
        for button in self.buttons:button.setEnabled(False)
        epoch = privacy.epoch
        from ..core.privacy import outbound_context
        def guarded():
            with outbound_context(privacy, epoch, "cloud"):
                return work()
        self._privacy_epoch = epoch
        self.task.submit((self.sequence,self.account(),operation),guarded)

    def connect_cloud(self):
        token=self.owner.cfg.data.anilist_access_token
        if not token or not self.account() or self.owner.cfg.data.anilist_sync_account.casefold()!=self.account():
            self.message.setText("Connect the active AniList account first.");return
        base=self.url.text().strip().rstrip("/")
        self.owner.cfg.set(companion_url=base)
        account=self.account()
        def work():
            profile=viewer(token,account)
            return dict(companion_request(base,"connect",data={"token":token,"account":profile["name"],
                        "user_id":profile["id"],"transport":"client-direct"}),base=base)
        self.submit("connect",work)

    def pair(self):
        session=self.session()
        if not session:self.message.setText("Connect this desktop to the cloud first.");return
        self.submit("pair",lambda:companion_request(session["url"],"pairing",session["token"],{}))

    def disconnect(self):
        session=self.session()
        if not session:return
        self.submit("disconnect",lambda:companion_request(session["url"],"logout",session["token"],{}))

    def preferences_changed(self):
        if not self.busy:self.sync()

    def sync(self):
        session=self.session()
        if not session or self.busy:return
        local=self.local_preferences()
        pending=json.dumps(local,sort_keys=True)!=session.get("last_preferences")
        def work():
            if pending and "version" in session:
                companion_request(session["url"],"preferences",session["token"],
                                  {"preferences":local,"version":session["version"]})
            warning=""
            try:refresh_cloud_library(session)
            except (ValueError,requests.RequestException) as exc:warning=str(exc)
            return dict(companion_request(session["url"],"state",session["token"]),_local_snapshot=local,_warning=warning)
        self.submit("sync",work)

    def receive(self,token,result):
        sequence,account,operation=token
        if sequence!=self.sequence:return
        self.busy=False
        for button in self.buttons:button.setEnabled(True)
        if (getattr(self, "_privacy_epoch", self.owner.controller.privacy.epoch) != self.owner.controller.privacy.epoch
                or self.owner.controller.privacy.blocked("cloud")):
            self.link.clear();self.message.setText("Privacy state changed; result discarded.");return
        if account!=self.account():self.link.clear();return
        if result.get("error"):
            self.message.setText(result["error"])
            # Pull the newer revision after a conflict; never silently overwrite it.
            if "changed on another device" in result["error"]:
                session=self.session()
                snapshot=self.local_preferences()
                self.submit("sync",lambda:dict(companion_request(session["url"],"state",session["token"]),
                                               _local_snapshot=snapshot,_conflict=True))
            return
        if operation=="connect":
            if result.get("account","").casefold()!=account:
                self.message.setText("The AniList token belongs to another account. Reconnect the selected account.");return
            self.save_session(account,{"token":result["token"],"url":result["base"]})
            self.message.setText("Connected. Syncing your library…");self.sync();return
        if operation=="disconnect":
            self.save_session(account,None);self.link.clear();self.message.setText("Desktop disconnected. Other paired devices remain connected.");return
        if operation=="pair":
            self.link.setText(result["url"]);self.expiry.start(600000)
            self.message.setText(f"Open this private link in your browser to pair {account}. It expires in 10 minutes and works once.");return
        if result.get("account","").casefold()!=account:
            self.message.setText("Companion account mismatch. Reconnect this desktop.");return
        preferences=result.get("preferences") or {}
        session=self.session();session["version"]=result["version"]
        changed_during_sync=result.get("_local_snapshot",self.local_preferences())!=self.local_preferences()
        if preferences and not changed_during_sync:
            profiles=dict(self.owner.cfg.data.taste_profiles)
            local_votes = profiles.get(account, {}).get("feedback", {})
            if "feedback" in preferences:
                preferences["feedback"] = {key:dict(local_votes.get(key, {}), **row)
                                           for key,row in preferences["feedback"].items()}
            profiles[account]=dict(profiles.get(account, {}), **{k:preferences[k] for k in ("favorite_genres","avoid_genres","feedback","notifications") if k in preferences})
            changes={"taste_profiles":profiles}
            if self.owner.cfg.data.theme != "scheduled" and preferences.get("theme") in ("dark","light","system","oled"):
                changes["theme"]=preferences["theme"]
            from ..core.streaming import SITES
            if preferences.get("streaming_site") in SITES:changes["streaming_site"]=preferences["streaming_site"]
            old_theme=self.owner.cfg.data.theme
            self.owner.cfg.set(**changes)
            if old_theme!=self.owner.cfg.data.theme:self.owner._apply_stylesheet()
        revision=json.dumps(result.get("library") or [],sort_keys=True)
        if revision!=self._library_revision:
            self._library_revision=revision
            # Use the normal AniList path so stale cloud snapshots cannot replace
            # newer desktop edits or bypass the controller's synchronization lock.
            self.owner.controller.refresh_library()
            self.owner.controller.refresh_calendar()
        session["last_preferences"]=(json.dumps(result.get("_local_snapshot"),sort_keys=True) if changed_during_sync
                                     else json.dumps(self.local_preferences(),sort_keys=True)) if preferences else ""
        self.save_session(account,session)
        self.message.setText("Loaded newer preferences from another device." if result.get("_conflict") else
                             "Cloud library and preferences are up to date.")
        if result.get("_warning"):self.message.setText("Cloud connected. Library refresh: "+result["_warning"])
        if not preferences or changed_during_sync:QTimer.singleShot(0,self.sync)
