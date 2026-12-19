"""Session-only Extension health. Never include page data in a report."""
import queue
from datetime import datetime

from PySide6.QtCore import QTimer

from ..core.episode_health import Cancelled, check_episodes
from ..core.integrations import VERSION


def run_health_check(page):
    """Only the deliberate Health button calls this; local refresh remains offline."""
    if page.task.running or not page.current_account() or page.private():
        return
    ctrl = page.owner.controller
    if not ctrl.cfg.data.detection_enabled:
        page.message("Resume Detection before checking public episode pages.")
        return
    epoch = page.privacy_token()
    progress = queue.SimpleQueue()

    def stopped():
        return (page.cancel.is_set() or not page.current_account() or page.privacy_token() != epoch
                or page.private() or not ctrl.cfg.data.detection_enabled)

    def work():
        try:
            if stopped():
                raise Cancelled
            manager = page.manager()
            rows = page.catalogue_rows(manager)
            summary = check_episodes(manager, rows, stopped, progress.put, ctrl.cfg.data.chrome_debugging_port)
            if stopped():
                raise Cancelled
            return {"rows": rows, "message": summary}
        except Cancelled:
            return {"message": "Health check cancelled."}
        except Exception:
            return {"error": "Health check failed. Refresh local installations and try again."}

    page.submit(work, "Verifying extensions for public episode checks…", cancellable=True)
    sequence = page.sequence
    timer = QTimer(page)

    def update():
        if sequence != page.sequence or not page.task.running or not page.current_account():
            timer.stop()
            timer.deleteLater()
        elif page.privacy_token() == epoch and not page.private():
            if stopped():
                page.notice.setText("Cancelling and closing temporary tabs…")
            else:
                while not progress.empty():
                    page.notice.setText(progress.get_nowait())

    timer.timeout.connect(update)
    timer.start(100)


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
    elif bridge["version"] and worker != required:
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
    if not snapshot:
        row.pop("episode_check", None)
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
    check = row.get("episode_check")
    if check and (not row.get("attempted") or check["state"] != "Skipped" and check["time"] > row["attempted"]):
        return check["state"]
    if not row.get("attempted"):
        return "Waiting"
    return "Healthy" if row.get("matched") == row["attempted"] else "No match"


def guidance(row, *, include_check=True):
    state = health_state(row)
    if state in ("Incompatible", "Blocked"):
        return row["health"]
    check = row.get("episode_check")
    if (include_check and check and not row.get("private") and state == check["state"]
            and check["time"] > (row.get("attempted") or 0)):
        return "Episode check: " + check["reason"]
    if state == "Conflict":
        return "Also matched: "+", ".join(row["conflict"]["candidates"])+". Selected: "+row["conflict"]["winner"]+(
            " (preferred)." if row["conflict"]["preferred"] else ". Adjust priority or prefer a host in Configuration.")
    return {
        "Skipped": "Automatic test skipped.",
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
    check = row.get("episode_check")
    automatic = (f"Episode check: {stamp(check['time'])} · {check['state']} · {check['reason']}\n"
                 if check else "")
    if check and not row.get("attempted") and not failure and not row.get("error"):
        return automatic + "No live playback detected this session."
    return (automatic + f"Last live attempt: {stamp(row.get('attempted'))}\nLast live success: {stamp(row.get('matched'))}\n"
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
