"""Opt-in live TMDB coverage probe using configured credentials, never printing them."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import ConfigManager
from src.anime.details import load_details
from src.anime.tmdb import TMDBClient
from src.anime.tmdb_arcs import TMDBArcProvider, episode_index

TITLES = [
    ("One Piece", 21, 37854), ("Naruto", 20, 46260),
    ("Naruto Shippuden", 1735, 31910), ("Bleach", 269, 30984),
    ("Hunter x Hunter (2011)", 11061, 46298), ("Dragon Ball Z", 813, 12971),
    ("Demon Slayer", 101922, 85937), ("Jujutsu Kaisen", 113415, 95479),
    ("Attack on Titan", 16498, 1429),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    cfg = ConfigManager(Path(os.environ["APPDATA"]) / "AniPresence" / "config.json")
    if not cfg.data.tmdb_credential:
        raise SystemExit("No configured TMDB credential; live verification skipped.")
    client = TMDBClient(cfg.data.tmdb_credential)
    report = {"checked_at": datetime.now(timezone.utc).isoformat(), "titles": []}
    try:
        for title, identity, series in TITLES:
            row = {"title": title, "anilist_id": identity, "tmdb_id": series}
            try:
                listing = client.episode_groups(series)
                row["story_collections"] = [
                    {k: g.get(k) for k in ("id", "name", "episode_count", "group_count")}
                    for g in listing.get("results", []) if g.get("type") == 5]
                entry = load_details({"anilist_id": identity})
                show = client.match(entry)
                row["matched_tmdb_id"] = show.get("tmdb_id")
                if show.get("tmdb_id") != series:
                    row["result"] = "Automatic series match unavailable"
                else:
                    index, _, evidence = episode_index(client, show, entry)
                    row.update(mapped_episodes=len(index), mapping_evidence=evidence)
                    document = TMDBArcProvider().fetch(client, show, entry)
                    row["result"] = "Available" if document else "Unavailable with current mapping/collection evidence"
                    if document:
                        row.update(collection_id=document["collection_id"], collection_name=document["collection_name"],
                                   arcs=len(document["arcs"]), covered_episodes=document["covered_episodes"],
                                   ambiguous_episodes=document["ambiguous_episodes"])
            except Exception as exc:
                row["result"] = "Live request failed"
                row["error_type"] = type(exc).__name__
            report["titles"].append(row)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(json.dumps(row), flush=True)
    finally:
        client.session.close()


if __name__ == "__main__":
    main()
