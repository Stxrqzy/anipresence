"""Readable explanations of detection snapshots. No network probes or secrets."""
import time


STAGES = {
    "ambiguous": ("Netflix · check the anime match", "Episode or title mapping is uncertain. Show the player labels or confirm the title and episode via manual correction."),
    "waiting": ("Waiting for the first poll", "Start an anime video in your browser."),
    "starting": ("Checking connections", "The next detection poll is in progress."),
    "browser": ("Browser not connected", "Enable AniPresence Bridge and refresh the watching tab, or launch the configured browser with remote debugging."),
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
    # The bridge does not identify which installed browser submitted a tab.
    # Do not label an extension report as the configured CDP browser.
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
    return {"title": title, "hint": hint, "rows": rows}
