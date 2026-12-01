"""Deterministic Rewind chapters over the existing provenance-aware analytics."""
from .watchlog import format_hours


def build_rewind(snapshot):
    totals = snapshot["totals"]
    measured = totals["anime_measured"]+totals["reading_measured"]
    common = f"{snapshot['mode']} · {snapshot['start']} — {snapshot['end']}"
    slides = [
        {"title": "Your story, remembered.", "subtitle": common, "metric": format_hours(measured),
         "caption": "measured watching & reading", "lines": [
             f"{format_hours(totals['anime_measured'])} anime playback",
             f"{format_hours(totals['reading_measured'])} active reading"],
         "source": "Measured local activity. Missing time is not reconstructed."},
        {"title": "The stories you stayed with.", "subtitle": common, "metric": "", "caption": "",
         "lines": [f"{row['title']} · {format_hours(row['measured'])}" for row in
                   sorted(snapshot["titles"], key=lambda r: (-r["measured"], r["title"])) if row["measured"] > 0][:5],
         "source": "Ranked by measured time in this range, not inferred completion or ratings."},
        {"title": "A rhythm of your own.", "subtitle": common, "metric": str(snapshot["active_days"]),
         "caption": "recorded active days", "lines": [f"{snapshot['best_streak']} days · longest recorded streak",
             f"{snapshot['unique_dated_episodes']} unique dated episodes",
             f"{snapshot['confirmed_chapters']} explicitly confirmed chapters",
             f"{snapshot['confirmed_rereads']} explicitly recorded rereads"],
         "source": "Active days/streaks include dated AniList estimates; feed dates are list-update dates."},
        {"title": "The worlds you explored.", "subtitle": common, "metric": "", "caption": "",
         "lines": [f"{genre} · {format_hours(seconds)}" for genre, seconds in snapshot["genres"].items() if seconds > 0][:5],
         "source": "Measured time is divided across known genres. Missing metadata is excluded."},
        {"title": snapshot["personality"], "subtitle": common, "metric": "", "caption": "",
         "lines": [snapshot["explanation"]],
         "source": "An explainable local activity summary, not a psychological assessment."},
        {"title": "Every number has a source.", "subtitle": common, "metric": format_hours(totals["anime_estimated"]),
         "caption": "dated AniList estimates", "lines": [f"{format_hours(totals['undated'])} undated activity",
             "Estimates are kept separate from measured playback.",
             "Reading time is never inferred from chapter progress.",
             "No missing history or release schedule was invented."],
         "source": "Undated activity appears only in All time. It is not spread across a calendar."},
    ]
    for slide in slides:
        if not slide["lines"]:
            slide["lines"] = ["Not enough recorded activity in this range yet."]
    return slides
