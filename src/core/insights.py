"""Cross-media analytics with explicit measured, estimated and undated sources."""
import csv
import json
from collections import defaultdict
from datetime import date, datetime, timedelta


def reading_summary(store, start, end):
    """Aggregate in SQLite; a large reading history does not inflate UI memory."""
    begin = datetime.combine(start, datetime.min.time()).timestamp()
    finish = datetime.combine(end+timedelta(days=1), datetime.min.time()).timestamp()
    with store.connect() as db:
        days = db.execute("""SELECT date(started,'unixepoch','localtime') AS day,sum(seconds) AS seconds
            FROM reading_sessions WHERE owner=? AND statistics_visible=1 AND started>=? AND started<? GROUP BY day""",
                          (store.owner, begin, finish)).fetchall()
        titles = db.execute("""SELECT media,sum(seconds) AS seconds FROM reading_sessions
            WHERE owner=? AND statistics_visible=1 AND started>=? AND started<? GROUP BY media ORDER BY seconds DESC""",
                            (store.owner, begin, finish)).fetchall()
        completions = db.execute("""SELECT count(*) FROM
            (SELECT DISTINCT media,chapter,volume FROM reading_sessions
              WHERE owner=? AND statistics_visible=1 AND started>=? AND started<? AND completed=1 AND chapter<>'')""",
                                (store.owner, begin, finish)).fetchone()[0]
        repeats = db.execute("""SELECT count(*) FROM reading_sessions WHERE owner=? AND started>=?
            AND started<? AND statistics_visible=1 AND completed=1 AND session LIKE 'reread:%'""",
                             (store.owner, begin, finish)).fetchone()[0]
    return {"days": {r["day"]: r["seconds"] for r in days},
            "titles": {r["media"]: r["seconds"] for r in titles}, "completed_chapters": completions,
            "rereads": repeats}


def build_insights(anime, reading, entries, start, end, mode="Combined", all_time=False):
    if mode not in {"Anime", "Reading", "Combined"} or start > end:
        raise ValueError("Select a valid media mode and date range")
    days = defaultdict(lambda: {"anime_measured": 0.0, "anime_estimated": 0.0, "reading_measured": 0.0})
    titles = []
    undated = 0
    episode_count = 0
    if mode != "Reading":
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
    if mode != "Anime":
        for day, seconds in reading["days"].items():
            days[day]["reading_measured"] += seconds
        references = {f"anilist:MANGA:{e['anilist_id']}": e for e in entries}
        for key, seconds in reading["titles"].items():
            entry = references.get(key) or {}
            titles.append({"media_type": "MANGA", "anilist_id": int(key.rsplit(":", 1)[1]),
                           "title": entry.get("title") or f"Reading title {key.rsplit(':', 1)[1]}",
                           "measured": seconds, "estimated": 0, "undated": 0, "genres": entry.get("genres") or []})
    totals = {key: sum(row[key] for row in days.values()) for key in
              ("anime_measured", "anime_estimated", "reading_measured")}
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
    measured = totals["anime_measured"]+totals["reading_measured"]
    if not measured:
        personality, reason = "A story still unfolding", "No measured activity in this range."
    elif len(genre_seconds) >= 8:
        personality, reason = "The explorer", f"Measured activity spans {len(genre_seconds)} genres."
    elif best >= 7:
        personality, reason = "The regular", f"Your longest recorded activity streak is {best} days."
    elif totals["reading_measured"] > totals["anime_measured"]:
        personality, reason = "The page turner", "More measured time reading than watching in this range."
    else:
        personality, reason = "The screen storyteller", "Most measured activity in this range is anime playback."
    chart_start = date.fromisoformat(min(days)) if all_time and days else start
    monthly = (end-chart_start).days > 120
    buckets = {}
    cursor = chart_start.replace(day=1) if monthly else chart_start
    while cursor <= end:
        buckets[cursor.isoformat()] = {"anime_measured": 0.0, "anime_estimated": 0.0, "reading_measured": 0.0}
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
        values = {"anime_measured": row["measured"] if row["media_type"] == "ANIME" else 0.0,
                  "anime_estimated": row["estimated"],
                  "reading_measured": row["measured"] if row["media_type"] == "MANGA" else 0.0}
        if len(title_chart) < 30:
            title_chart[f"{row['title']} ({row['media_type']} · {row.get('anilist_id') or len(title_chart)+1})"] = values
        for genre in row["genres"]:
            target = genre_chart.setdefault(genre, dict.fromkeys(values, 0.0))
            for key, amount in values.items():
                target[key] += amount/max(1, len(row["genres"]))
    return {"schema": 1, "mode": mode, "start": start.isoformat(), "end": end.isoformat(),
            "chart_titles": title_chart, "chart_genres": genre_chart,
            "chart": buckets, "bucket": "month" if monthly else "day",
            "days": dict(sorted(days.items())), "totals": dict(totals, undated=undated),
            "titles": ordered_titles,
            "unique_dated_episodes": episode_count,
            "confirmed_chapters": reading["completed_chapters"] if mode != "Anime" else 0,
            "confirmed_rereads": reading.get("rereads", 0) if mode != "Anime" else 0,
            "active_days": len(active), "best_streak": best,
            "genres": dict(sorted(genre_seconds.items(), key=lambda item: item[1], reverse=True)),
            "personality": personality, "explanation": reason,
            "notes": ["AniList activity dates are list-update dates, not playback timestamps.",
                      "Undated progress is only included when All time is selected.",
                      "Reading time is measured foreground activity, never estimated from chapter progress.",
                      "Reading measurement chunks are assigned to their local start date.",
                      "Repeat reading is not inferred from cumulative chapter progress."]}


def export_insights(snapshot, path, kind):
    if kind == "JSON":
        with open(path, "w", encoding="utf-8") as stream:
            json.dump(snapshot, stream, ensure_ascii=False, indent=2, allow_nan=False)
    elif kind == "CSV":
        with open(path, "w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["date", "anime_measured_seconds", "anime_estimated_seconds", "reading_measured_seconds"])
            for day, row in snapshot["days"].items():
                writer.writerow([day, row["anime_measured"], row["anime_estimated"], row["reading_measured"]])
    else:
        raise ValueError("Unknown analytics export")
