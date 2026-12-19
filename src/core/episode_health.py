"""One-shot, read-only adapter checks. No controller, playback or reporting calls."""
import time
from collections import Counter
from urllib.parse import urlsplit

from anipresence_sdk.runtime import Runtime

from ..browser.episode_health import SAMPLES, Cancelled, Skipped, browser
from .integrations import IntegrationRuntime

_SUBSCRIPTION = {
    "official-crunchyroll", "official-hidive", "official-netflix", "official-hulu",
    "official-prime-video", "official-disney-plus",
}


def _skip(row):
    identity = row["package"]["id"]
    if row.get("unavailable") or row["health"].startswith("Blocked"):
        return "Blocked or incompatible installation."
    if row["installed"].get("enabled") is not True:
        return "Extension disabled."
    if row.get("local") or row.get("development"):
        return "Local and development extensions use manual tests."
    if identity in _SUBSCRIPTION:
        return "Sign-in or subscription may be required."
    if identity in ("official-gogoanime", "official-animetwist"):
        return "Legacy service; no verified public destination."
    if identity not in SAMPLES:
        return "No reviewed public episode. Use Test Detection."
    if identity in ("animex", "reanime"):
        if row.get("source") != "community-stable" or row["package"]["kind"] != "anime-sdk":
            return "Requires the signed community installation."
    elif not row.get("official"):
        return "Requires the bundled adapter."


def _trial(manager, row):
    """Recheck the installed revision, trust and signed receipt before opening a tab."""
    identity = row["package"]["id"]
    saved = manager.store.get("integrations", identity)
    if not saved or saved["revision"] != row["revision"] or saved["body"] != row["installed"]:
        raise Skipped("Installation changed. Refresh and try again.")
    body = saved["body"]
    package = manager.trusted(body["package"])
    if package["id"] != identity or body.get("enabled") is not True:
        raise Skipped("Installation unavailable.")
    trial = IntegrationRuntime(manager.store.path, manager.app_version, manager.extension_version)
    trial.account = manager.store.account
    trial.packages = (package,)
    if package["kind"] == "anime-sdk":
        manager.remote.authorize(package, "community-stable", require_receipt=True)
        runtime = Runtime(package["rules"]["manifest"], package["rules"]["extract"], body.get("settings", {}))
        if urlsplit(SAMPLES[identity].url).hostname not in runtime.domains:
            raise Skipped("Episode outside installed permissions.")
        trial.sdk[identity] = runtime
    return trial


def _check(client, manager, row, stopped):
    identity = row["package"]["id"]
    sample = SAMPLES[identity]
    try:
        trial = _trial(manager, row)
    except ValueError:
        return "Skipped", "Check installation, trust and settings."
    context = client.read(identity, trial.collection_plans())
    if stopped():
        raise Cancelled
    result = trial.anime(context)
    if identity in trial.errors:
        return "Malfunctioning", "Adapter failed on the public episode."
    if (result and result.extension_id == identity and str(result.episode) == str(sample.episode)
            and sample.series.casefold() in result.cleaned_title.casefold()):
        return "Healthy", "Series and episode extracted from a public page."
    return "No match", "The adapter missed the expected series or episode."


def check_episodes(manager, rows, stopped, progress, tracking_port):
    """Attach redacted results only to the new catalogue rows awaiting UI delivery."""
    results = Counter()
    pending = {}

    def record(row, state, reason):
        row["episode_check"] = {"state": state, "reason": reason, "time": time.time()}
        results[state] += 1

    for item in rows:
        if item["is_installed"]:
            row = item.get("current", item)
            reason = _skip(row)
            if reason:
                record(row, "Skipped", reason)
            else:
                pending[row["package"]["id"]] = row
    if stopped():
        raise Cancelled
    total = len(pending)
    if total:
        try:
            with browser(stopped, tracking_port) as client:
                for identity, sample in SAMPLES.items():
                    if stopped():
                        raise Cancelled
                    if identity not in pending:
                        continue
                    row = pending[identity]
                    progress(f"Checking {total-len(pending)+1} of {total} · {urlsplit(sample.url).hostname}")
                    try:
                        state, reason = _check(client, manager, row, stopped)
                    except Skipped as exc:
                        state, reason = "Skipped", str(exc)
                    record(row, state, reason)
                    pending.pop(identity)
        except Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001 - never expose browser exceptions to the UI
            # Never forward browser exceptions (may contain URLs or profile paths).
            reason = str(exc) if isinstance(exc, Skipped) else "Temporary browser unavailable."
            for row in pending.values():
                record(row, "Skipped", reason)
            if not pending:
                return "Checks finished, but temporary browser cleanup failed. Close the temporary browser."
    if stopped():
        raise Cancelled
    return (f"Episode checks: {results['Healthy']} matched · {results['No match']} no match · "
            f"{results['Malfunctioning']} failed · {results['Skipped']} skipped. Select a row for details.")
