"""Local, session-only Extension health. Never include page data in a report."""
from datetime import datetime

from ..core.integrations import VERSION


def stamp(value):
    try:
        return datetime.fromtimestamp(value).strftime("%d %b %Y, %H:%M") if value else "Never"
    except (ValueError, TypeError, OverflowError, OSError):
        return "Unknown"


def bridge_health(bridge):
    """Bridge reports originate in the browser. Only display version numbers."""
    def version(value):
        return value if isinstance(value, str) and VERSION.fullmatch(value) else "unknown"

    worker = version(bridge["version"])
    readers = sorted({version(v) for v in bridge["readers"]})
    required = bridge["expected"]
    if bridge["rejected"]:
        hint = "Token mismatch. Reload Bridge or check its Options page."
    elif not bridge["connected"]:
        hint = "Not reporting. Enable Bridge and refresh a watching tab."
    elif worker != required:
        hint = "Update or reload Bridge, then refresh watching tabs."
    elif any(v != required for v in readers):
        hint = "Refresh watching tabs to load the current reader."
    elif not readers:
        hint = "Connected. Open an episode to test detection."
    else:
        hint = "Connected."
    return f"Bridge {worker}  ·  Expected {required}  ·  Readers: {', '.join(readers[:4]) or 'none'}\n{hint}"


def observe(row, snapshot):
    """Overlay a runtime snapshot on verified, locally installed metadata."""
    identity = row["package"]["id"]
    conflict = snapshot.get("conflict")
    row.update(attempted=snapshot.get("attempts", {}).get(identity),
               matched=snapshot.get("matches", {}).get(identity),
               last_error=snapshot.get("last_errors", {}).get(identity),
               error=snapshot.get("errors", {}).get(identity),
               conflict=conflict if conflict and identity in conflict["candidates"] else None,
               private=not snapshot)


def health_state(row):
    if row.get("unavailable") or row["health"].startswith("Blocked"):
        reason = row["health"].lower()
        if "incompatible" in reason or "browser extension" in reason:
            return "Incompatible"
        return "Blocked"
    if not (row["installed"] or {}).get("enabled"):
        return "Disabled"
    if row.get("private"):
        return "Private"
    if row.get("error"):
        return "Malfunctioning"
    if row.get("conflict"):
        return "Conflict"
    if not row.get("attempted"):
        return "Waiting"
    return "Healthy" if row.get("matched") == row["attempted"] else "No match"


def guidance(row):
    state = health_state(row)
    if state in ("Incompatible", "Blocked"):
        return row["health"]
    if state == "Conflict":
        return "Also matched: "+", ".join(row["conflict"]["candidates"])+". Selected: "+row["conflict"]["winner"]+(
            " (preferred)." if row["conflict"]["preferred"] else ". Adjust priority or prefer a host in Configuration.")
    return {
        "Disabled": "Enable this extension to start detection.",
        "Private": "Session diagnostics are hidden in private modes.",
        "Malfunctioning": "Check settings, then test again or roll back a recent update.",
        "Waiting": "Play an episode on a supported domain to check detection.",
        "Healthy": "Metadata extracted. This does not verify playback or synchronization.",
        "No match": "No metadata extracted. Check the episode page and refresh its player.",
    }[state]


def timeline(row):
    if row.get("private"):
        return "Session diagnostics are hidden in private modes."
    failure = row.get("last_error")
    return (f"Last attempt: {stamp(row.get('attempted'))}\nLast success: {stamp(row.get('matched'))}\n"
            + ("Last error: "+stamp(failure[0])+" · "+failure[1] if failure else
               "Current error: "+row["error"] if row.get("error") else "Last error: None recorded"))


def diagnostic_report(rows, bridge, app_version):
    """Allowlist fields. Omit local project identities, settings and free-form messages."""
    lines = [f"AniPresence {app_version} · Extension health", bridge]
    for row in rows:
        identity = "local project" if row.get("development") or row.get("local") else row["package"]["id"]
        lines.append(f"{identity} {row['installed_version']} · {health_state(row)}"
                     f" · last attempt: {stamp(row.get('attempted'))} · last success: {stamp(row.get('matched'))}"
                     f" · last error: {stamp((row.get('last_error') or [None])[0])}")
    return "\n".join(lines)
