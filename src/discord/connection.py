"""Worker-owned Discord and Vencord health, retry scheduling and UI snapshots."""
import threading
import time

from pypresence.exceptions import InvalidID, ServerError


def selected(config):
    return {"discord": ("discord",), "vencord": ("vencord",),
            "both": ("discord", "vencord")}.get(config.rpc_broadcast, ())


def valid_id(value):
    return value.isascii() and value.isdigit() and 0 < len(value) <= 20 and int(value) > 0


class PresenceConnection:
    def __init__(self, controller):
        self.owner = controller
        self.request = threading.Event()
        self.checking = False
        self.settings = None
        self.next_check = 0
        self.retry = {}
        self.failures = {}

    def record(self, channel, ok, kind, hint=""):
        owner = self.owner
        now = time.time()
        previous = owner._diagnostic_channels.get(channel, {})
        if ok is not False:
            self.retry.pop(channel, None)
            self.failures.pop(channel, None)
        elif ok is False:
            count = self.failures.get(channel, 0) + 1
            self.failures[channel] = count
            self.retry[channel] = time.monotonic() + (5, 10, 20, 30)[min(count-1, 3)]
        owner._diagnostic_channels = {
            **owner._diagnostic_channels,
            channel: {"ok": ok, "kind": kind, "at": now, "hint": hint,
                      "last_send": now if ok and kind == "send" else previous.get("last_send", 0)},
        }

    def failed(self, channel, error=None):
        if channel == "vencord":
            hint = "Enable the AniPresence plugin in Vencord and restart Discord. Check local port 6339."
        elif isinstance(error, InvalidID):
            hint = "Discord rejected the Application ID. Copy the numeric ID from the Developer Portal."
        elif isinstance(error, ServerError):
            hint = "Discord rejected the activity. Check your presence text, artwork and button URLs."
        else:
            hint = "Open Discord desktop, sign in, and run both apps with the same Windows permissions."
        if channel == "discord":
            self.owner.discord.discard()
        last = self.owner._last_sent
        if last:
            last.pop(channel, None)
        self.record(channel, False, "error", hint)
        if self.failures[channel] == 1:
            self.owner.bridge.log.emit(f"{channel.title()}: {hint} Retrying automatically.")

    def ready(self, channel):
        return time.monotonic() >= self.retry.get(channel, 0)

    def maintain(self):
        """Run only on the controller worker. Return True if a fresh poll is needed."""
        owner, cfg = self.owner, self.owner.cfg.data
        settings = (cfg.rpc_enabled, cfg.rpc_broadcast, cfg.discord_application_id.strip(),
                    owner.privacy.blocked("presence"))
        repair = self.request.is_set()
        reset = repair or settings != self.settings
        now = time.monotonic()
        if not reset and now < self.next_check:
            return False
        self.next_check = now + 2
        if reset:
            self.checking = True
            self.request.clear()
            previous, self.settings = self.settings, settings
            if previous is not None:
                if owner.discord.is_connected:
                    owner.discord.close()
                if previous[0] and previous[1] in ("vencord", "both") and not previous[3]:
                    owner.vencord.clear()
            owner._last_sent = None
            owner._diagnostic_channels = {}
            self.retry.clear()
            self.failures.clear()
        if not settings[0] or settings[3]:
            self.checking = False
            self.publish()
            return False
        refresh = reset
        for channel in selected(cfg):
            if not self.ready(channel):
                continue
            row = owner._diagnostic_channels.get(channel, {})
            try:
                if channel == "discord":
                    if not valid_id(settings[2]):
                        continue
                    if owner.discord.is_connected and owner.discord.alive():
                        continue
                    owner._connect_discord()
                    self.record(channel, True, "connection")
                    refresh = True
                elif not row or row.get("ok") is False or time.time()-row["at"] >= 20:
                    available = owner.vencord.health()
                    if available is False:
                        self.failed(channel)
                    elif row.get("ok") is not True:
                        self.record(channel, available, "connection")
                        refresh |= available is True or row.get("ok") is False
                    else:
                        self.record(channel, True, "connection")
            except Exception as exc:
                self.failed(channel, exc)
        self.checking = False
        self.publish()
        return refresh

    def publish(self):
        status = self.snapshot()
        self.owner._set_discord_status(status["state"] == "Connected", status["state"])

    def snapshot(self):
        """Passive snapshot: no IPC, account identifiers or activity payloads."""
        cfg = self.owner.cfg.data
        rows = self.owner._diagnostic_channels
        paused = self.owner.privacy.blocked("presence")
        channels = {}
        for channel in selected(cfg):
            row = rows.get(channel, {})
            if not cfg.rpc_enabled:
                state, hint = "Disabled", "Turn on Discord presence to share your activity."
            elif paused:
                state, hint = "Private", "Incognito is blocking presence. Your activity stays private."
            elif channel == "discord" and not valid_id(cfg.discord_application_id.strip()):
                state, hint = "Setup needed", "Enter the numeric Application ID from the Discord Developer Portal."
            elif self.checking or self.request.is_set() or not row:
                state, hint = "Reconnecting", "Checking the local connection…"
            elif row["ok"] is False:
                delay = max(1, round(self.retry.get(channel, 0)-time.monotonic()))
                state = "Reconnecting" if self.failures.get(channel, 0) < 3 else "Disconnected"
                hint = f"{row['hint']} Retrying in {delay}s."
            elif row["ok"] is None:
                state, hint = "Waiting", "Older plugin detected. Play an episode to verify delivery."
            else:
                state = "Connected"
                hint = ("The last activity was acknowledged." if row.get("last_send") else
                        "Ready to share when you play an episode.")
            channels[channel] = {"state": state, "hint": hint, "last_send": row.get("last_send", 0)}
        states = {row["state"] for row in channels.values()}
        state = next(iter(states)) if len(states) == 1 else "Partial" if "Connected" in states else "Check setup"
        return {"state": state, "channels": channels, "pending": self.checking or self.request.is_set()}
