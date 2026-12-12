"""Anime analytics with explicit measured, estimated and undated sources."""
import csv
import json
from collections import defaultdict
from datetime import date, timedelta


def build_insights(anime, start, end, *, all_time=False):
    if start > end:
        raise ValueError("Select a valid date range")
    days = defaultdict(lambda: {"anime_measured": 0.0, "anime_estimated": 0.0})
    titles = []
    undated = 0
    episode_count = 0
    estimated_days = defaultdict(float)
    for row in anime.get("titles", []):
        measured = estimated = 0
        for day, seconds in row.get("days", {}).items():
            if start.isoformat() <= day <= end.isoformat():
                estimate = min(seconds, (row.get("estimated_days") or {}).get(day, 0))
                estimated_days[day] += estimate
                measured += max(0, seconds-estimate); estimated += estimate
        undated_row = max(0, row.get("seconds", 0)-sum(row.get("days", {}).values())) if all_time else 0
        undated += undated_row
        if measured or estimated or undated_row:
            titles.append({"media_type": "ANIME", "anilist_id": row.get("media_id"),
                           "title": row.get("title") or "Unknown", "measured": measured,
                           "estimated": estimated, "undated": undated_row,
                           "genres": row.get("genres") or []})
    for day, seconds in anime.get("days", {}).items():
        if start.isoformat() <= day <= end.isoformat():
            estimate = min(seconds, estimated_days[day])
            days[day]["anime_measured"] = max(0, seconds-estimate)
            days[day]["anime_estimated"] = estimate
    episode_count = sum(start.isoformat() <= day <= end.isoformat()
                        for day in anime.get("episodes", {}).values() if day)
    totals = {key: sum(row[key] for row in days.values()) for key in
              ("anime_measured", "anime_estimated")}
    active = sorted(day for day, values in days.items() if sum(values.values()) > 0)
    best = run = 0; previous = None
    for day in active:
        parsed = date.fromisoformat(day)
        run = run+1 if previous and parsed-previous == timedelta(days=1) else 1
        best = max(best, run); previous = parsed
    genre_seconds = defaultdict(float)
    for row in titles:
        # One title's measured time is apportioned across its genres, not multiplied.
        for genre in row["genres"]:
            genre_seconds[genre] += row["measured"]/max(1, len(row["genres"]))
    measured = totals["anime_measured"]
    if not measured:
        personality, reason = "A story still unfolding", "No measured activity in this range."
    elif len(genre_seconds) >= 8:
        personality, reason = "The explorer", f"Measured activity spans {len(genre_seconds)} genres."
    elif best >= 7:
        personality, reason = "The regular", f"Your longest recorded activity streak is {best} days."
    else:
        personality, reason = "The screen storyteller", "You recorded anime playback in this range."
    chart_start = date.fromisoformat(min(days)) if all_time and days else start
    monthly = (end-chart_start).days > 120
    buckets = {}
    cursor = chart_start.replace(day=1) if monthly else chart_start
    while cursor <= end:
        buckets[cursor.isoformat()] = {"anime_measured": 0.0, "anime_estimated": 0.0}
        cursor = ((cursor.replace(year=cursor.year+1, month=1) if cursor.month == 12
                   else cursor.replace(month=cursor.month+1)) if monthly else cursor+timedelta(days=1))
    for day, values in days.items():
        bucket = day[:7]+"-01" if monthly else day
        if bucket in buckets:
            for key, seconds in values.items():
                buckets[bucket][key] += seconds
    ordered_titles = sorted(titles, key=lambda r: r["measured"]+r["estimated"]+r["undated"], reverse=True)
    title_chart, genre_chart = {}, {}
    for row in ordered_titles:
        values = {"anime_measured": row["measured"], "anime_estimated": row["estimated"]}
        if len(title_chart) < 30:
            title_chart[f"{row['title']} ({row['media_type']} · {row.get('anilist_id') or len(title_chart)+1})"] = values
        for genre in row["genres"]:
            target = genre_chart.setdefault(genre, dict.fromkeys(values, 0.0))
            for key, amount in values.items():
                target[key] += amount/max(1, len(row["genres"]))
    return {"schema": 2, "mode": "Anime", "start": start.isoformat(), "end": end.isoformat(),
            "chart_titles": title_chart, "chart_genres": genre_chart,
            "chart": buckets, "bucket": "month" if monthly else "day",
            "days": dict(sorted(days.items())), "totals": dict(totals, undated=undated),
            "titles": ordered_titles,
            "unique_dated_episodes": episode_count,
            "active_days": len(active), "best_streak": best,
            "genres": dict(sorted(genre_seconds.items(), key=lambda item: item[1], reverse=True)),
            "personality": personality, "explanation": reason,
            "notes": ["AniList activity dates are list-update dates, not playback timestamps.",
                      "Undated progress is only included when All time is selected.",
                      "Measured playback and AniList estimates remain separate."]}


def export_insights(snapshot, path, kind):
    if kind == "JSON":
        with open(path, "w", encoding="utf-8") as stream:
            json.dump(snapshot, stream, ensure_ascii=False, indent=2, allow_nan=False)
    elif kind == "CSV":
        with open(path, "w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["date", "anime_measured_seconds", "anime_estimated_seconds"])
            for day, row in snapshot["days"].items():
                writer.writerow([day, row["anime_measured"], row["anime_estimated"]])
    else:
        raise ValueError("Unknown analytics export")
