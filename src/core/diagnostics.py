"""Readable explanations of detection snapshots. No network probes or secrets."""
import time
from ..browser.extension import BROWSERS


STAGES = {
    "ambiguous": ("Netflix · check the anime match", "Episode or title mapping is uncertain. Show the player labels or confirm the title and episode via manual correction."),
    "waiting": ("Waiting for the first poll", "Start an anime video in your browser."),
    "starting": ("Checking connections", "The next detection poll is in progress."),
    "browser": ("Browser not connected", "Enable AniPresence Bridge, then refresh the watching tab. Use Repair connection if Bridge is already enabled."),
    "bridge_idle": ("Bridge connected · waiting for video", "Play an episode in a browser tab. If it is already playing, refresh the tab and check Bridge site access."),
    "no_tabs": ("Browser connected · no tabs", "Open an anime episode in this browser."),
    "no_video": ("No readable video", "Start the player and refresh the tab. If it uses an embedded player, allow the extension on the player site too."),
    "unsupported": ("Video found · title not recognized", "Open an episode page on a supported site, or add its host under Settings → Custom detection sites."),
    "matching": ("Video found · matching title", "Looking up the detected title on AniList."),
    "unmatched": ("Video found · no AniList match", "Use Wrong match? on Overview to correct the title. Failed lookups are retried after five minutes."),
    "match_error": ("Video found · AniList unavailable", "Check your connection and try again later. Detection can continue using the page title."),
    "matched": ("Detection working", "The player and anime title were recognized."),
    "manual": ("Manual presence active", "Clear the manual presence to resume automatic detection."),
    "paused": ("Auto detection paused", "Enable auto detection to resume reading your browser."),
    "error": ("Detection poll failed", "Check the extension connection and refresh the watching tab. Details are in the technical log."),
    "browser_error": ("Browser connection interrupted", "Reopen the browser or refresh the extension's watching tab. AniPresence will retry automatically."),
}


def browser_connection(config, bridge, snapshot, *, started=0, repair_at=0, repairing=False, error="", now=None):
    """Use authenticated activity for reachability and fresh samples for playback."""
    now = time.time() if now is None else now
    active = snapshot.get("browser")
    names = bridge["browsers"]
    players = bridge["players"]
    name = active if active in players else " + ".join(p or "Bridge" for p in players or names)
    name = name or "Bridge"
    last = bridge["last_activity"]
    pending = repair_at and repair_at > last and now - repair_at < 35
    cdp = (config.remote_debugging_fallback and snapshot.get("source") == "CDP"
           and snapshot.get("stage") not in ("browser", "browser_error", "error", "starting")
           and now - snapshot.get("at", 0) <= max(30, 3 * config.poll_interval_seconds))
    state = "Disconnected"
    if repairing:
        state, hint = "Reconnecting", "Checking the local port and refreshing the pairing file…"
    elif not bridge["connected"] and cdp:
        name = config.browser.title()
        state = "Waiting for video" if snapshot["stage"] in ("no_tabs", "no_video") else "Connected"
        hint = f"Using remote debugging on port {config.chrome_debugging_port}. Bridge will take over when it connects."
    elif not config.extension_enabled:
        hint = "Bridge is disabled. Repair connection enables it and updates the installed pairing file."
    elif not bridge["running"] and not last:
        if not started:
            state, hint = "Reconnecting", "Starting the local Bridge…"
        else:
            hint = "Couldn’t open a local port. Retrying every 15 seconds. Check app permissions if this continues."
    elif pending or (not last and started and now - started < 35 and not bridge["rejected"]):
        state = "Reconnecting"
        hint = ("Pairing refreshed. " if pending else "") + "Waiting for Bridge. Open the browser or allow up to 30 seconds for its next check."
    elif bridge["rejected"] and not bridge["connected"]:
        hint = "The pairing token was rejected. Repair the installed copy or update the port and token in Bridge Options."
    elif bridge["reconnecting"]:
        state, hint = "Reconnecting", "The last browser check is late. Reopen your browser or reload Bridge if it stays offline."
    elif not bridge["connected"]:
        hint = "No reply from Bridge. Open the browser, enable AniPresence Bridge and check its site access."
    else:
        paused = not config.detection_enabled or snapshot.get("stage") == "paused"
        state = "Connected" if bridge["video"] or paused else "Waiting for video"
        hint = "Bridge is receiving video from a browser tab." if bridge["video"] else "Play an episode. If it’s already playing, refresh the tab and check site access."
        if snapshot.get("stage") in ("unsupported", "unmatched", "match_error") and bridge["video"]:
            hint = STAGES[snapshot["stage"]][1]
        if paused:
            hint = "Automatic detection is paused. Resume it to recognize episodes."
        elif bridge["version"] and bridge["version"] != bridge["expected"]:
            hint = f"Reload Bridge {bridge['expected']} on your browser’s Extensions page, then refresh your playback tabs."
        elif any(v != bridge["expected"] for v in bridge["readers"]):
            hint = "A tab is using an older reader. Refresh open playback tabs."
        elif bridge["rejected"]:
            hint = "One browser is connected, but another pairing was rejected. Check Bridge Options in the other browser."
        elif repair_at and last >= repair_at and now - repair_at < 12:
            hint = "Connection verified. Bridge responded with the refreshed settings."
    return {**bridge, "name": name, "state": state, "hint": error or hint,
            "repairing": repairing, "fallback": bool(cdp and not bridge["connected"])}


def detection_report(config, snapshot, extension, channels, now=None):
    now = time.time() if now is None else now
    stage = snapshot.get("stage", "waiting")
    if not config.detection_enabled and stage != "manual":
        stage = "paused"
    title, hint = STAGES.get(stage, STAGES["waiting"])
    at = snapshot.get("at", 0)
    age = max(0, int(now - at)) if at else None
    if at and age > max(30, config.poll_interval_seconds * 3):
        title = "Detection status is stale"
        hint = "The current poll is taking longer than expected. Check the technical log if it does not recover."
    if stage == "matched" and snapshot.get("confidence", 100) < config.min_match_score and title != "Detection status is stale":
        title = "Check the anime match"
        hint = "The match confidence is low. Use Wrong match? on Overview to confirm or replace it."
    if extension.get("rejected") and snapshot.get("source") != "CDP":
        hint += " The extension reported a token mismatch; reload it or check its Options page."
    source = snapshot.get("source") or "Waiting"
    browser = config.browser.title() if source == "CDP" else "Extension browser" if source == "Extension" else "Not detected"
    if source == "Extension":
        name = snapshot.get("browser")
        browser = name if name in BROWSERS else "Extension browser"
        if stage == "bridge_idle":
            browser = ", ".join(extension.get("browsers", [])) or browser
        if stage == "browser" and not extension.get("connected"):
            browser = "Not detected"
    player = snapshot.get("player") or "No player selected"
    match = snapshot.get("match") or "Not attempted"
    if snapshot.get("confidence") is not None:
        match += f' · {snapshot["confidence"]:.0f}%'
    rows = {
        "Browser": browser,
        "Detection source": f'{source} · {snapshot.get("tabs", 0)} tab(s)',
        "Player": player,
        "Detected title": snapshot.get("title") or "—",
        "Episode": str(snapshot.get("episode") or "Unknown"),
        "AniList match": match,
        "Last poll": f"{age}s ago" if age is not None else "Not yet",
    }
    if snapshot.get("netflix"):
        rows["Netflix"] = snapshot["netflix"]
        if stage == "unsupported":
            hint = snapshot["netflix"]
    for name, channel in (("Discord RPC", "discord"), ("Vencord", "vencord")):
        health = channels.get(channel) or {}
        if not config.rpc_enabled:
            value = "Presence disabled"
        elif config.rpc_broadcast not in (channel, "both"):
            value = "Not selected"
        elif channel == "discord" and not config.discord_application_id.strip():
            value = "Missing Application ID · Set it in Detection & Discord"
        elif health.get("ok"):
            value = "Connected" if health.get("kind") == "connection" else "Last send acknowledged"
        elif health.get("at"):
            value = ("Connection/send failed · Open Discord desktop and reconnect" if channel == "discord"
                     else "Unreachable · Enable the AniPresence Vencord plugin")
        else:
            value = "Waiting for connection" if channel == "discord" else "Waiting for a presence update"
        if health.get("at") and config.rpc_enabled and config.rpc_broadcast in (channel, "both"):
            value += f' · {max(0, int(now - health["at"]))}s ago'
        rows[name] = value
    if snapshot.get("suppression") and config.rpc_enabled:
        hint += " " + snapshot["suppression"]
    return {"title": title, "hint": hint, "rows": rows, "stage": stage}
