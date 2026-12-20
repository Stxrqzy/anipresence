"""Local calendar weeks built only from measured WatchLog day buckets."""
from datetime import date, timedelta
import math

from .media_identity import MediaIdentity
from ..credentials import redact_credentials


def monday(day):
    return day - timedelta(days=day.weekday())


def duration(seconds):
    if 0 < seconds < 1:
        return "<1s"
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02}m" if hours else f"{minutes}m {seconds:02}s" if minutes else f"{seconds}s"


def _seconds(days, day):
    value = days.get(day.isoformat())
    return value if type(value) in (int, float) and 0 < value <= 25 * 3600 and math.isfinite(value) else 0


def weekly_report(measured_days, start, titles=None, *, today=None, library=(), hide_adult=True):
    """Never use lifetime totals, list progress, feed estimates or episode runtimes."""
    today = today or date.today()
    if start != monday(start) or start > today:
        raise ValueError("Choose a week starting on a Monday through today.")
    dates = [start + timedelta(days=i) for i in range(7)]
    days = [(day, _seconds(measured_days, day) if day <= today else None) for day in dates]
    total = sum(seconds or 0 for _, seconds in days)
    previous = sum(_seconds(measured_days, day - timedelta(days=7)) for day in dates if day <= today)
    active = sum(bool(seconds) for _, seconds in days)
    peak = max(days, key=lambda pair: pair[1] or 0)[0] if total else None
    report = {"start": start, "end": dates[-1], "days": days, "active_days": active,
              "seconds": total, "previous_seconds": previous, "peak": peak, "top": []}
    if not total or not titles:
        return report

    # Use only the requested seven keys, including for legacy title-only records.
    rows = [dict(row, title=row.get("title") or name) for name, row in titles.items()
            if isinstance(row, dict) and isinstance(row.get("days"), dict) and row["days"]]
    resolver = MediaIdentity([*rows, *library])
    hidden = {resolver.key(row) for row in [*rows, *library] if hide_adult and row.get("is_adult")}
    totals = {}
    for row in rows:
        key = resolver.key(row)
        if key in hidden:
            continue
        seconds = sum(_seconds(row["days"], day) for day, recorded in days if recorded)
        if seconds:
            title = redact_credentials(resolver.title(row))[:150]
            totals[key] = (title, totals.get(key, ("", 0))[1] + seconds)
    report["top"] = sorted(totals.values(), key=lambda item: (-item[1], item[0].casefold()))[:3]
    return report
