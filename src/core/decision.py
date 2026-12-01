"""Transparent decision filters layered over the existing taste engine."""
import hashlib

from ..anime.taste import rank_candidates
from .organization import number

MOODS = {"Any": (), "Comforting": ("Slice of Life", "Comedy"), "Exciting": ("Action", "Adventure"),
         "Thoughtful": ("Drama", "Mystery", "Psychological"), "Romantic": ("Romance",),
         "Otherworldly": ("Fantasy", "Sci-Fi", "Supernatural")}


def decide(entries, library, preferences=None, *, kind="ANIME", mood="Any", genres=(),
           minutes=None, minimum_score=0, year_from=None, year_to=None, max_units=None,
           releasing="", familiar=True, surprise="", reading_minutes=10):
    if mood not in MOODS or kind not in {"ANIME", "MANGA"}:
        raise ValueError("Invalid decision preference")
    candidates = []
    for entry in entries:
        if entry.get("media_type", "ANIME") != kind or entry.get("status") in {"COMPLETED", "DROPPED"}:
            continue
        commitment = number(entry.get("duration_minutes")) if kind == "ANIME" else reading_minutes
        score, year = number(entry.get("mean_score")), number(entry.get("season_year"))
        if minimum_score and (score is None or score < minimum_score):
            continue
        if year_from and (year is None or year < year_from) or year_to and (year is None or year > year_to):
            continue
        if max_units and (not entry.get("total") or entry["total"] > max_units):
            continue
        if releasing and entry.get("media_status") != releasing:
            continue
        if genres and not set(genres).issubset(entry.get("genres") or []):
            continue
        if minutes and (not commitment or commitment > minutes):
            continue
        candidates.append(dict(entry, commitment_minutes=commitment, time_estimated=kind == "MANGA"))
    ranked = rank_candidates(candidates, [e for e in library if e.get("media_type", "ANIME") == kind],
                             preferences, include_listed=True)
    for entry in ranked:
        match = sorted(set(entry.get("genres") or []) & set(MOODS[mood]))
        affinity = entry["affinity"]
        entry["decision_score"] = (affinity if familiar else -affinity)+3*len(match)
        reasons = list(entry["taste_reasons"]) if familiar else ["Explores genres outside your strongest recorded affinities"]
        if match:
            reasons.insert(0, "Mood match: "+", ".join(match))
        if minutes:
            reasons.append("One episode/chapter fits your time budget" +
                           (" using your reading-time estimate" if kind == "MANGA" else ""))
        entry["decision_reasons"] = reasons
    ranked.sort(key=lambda e: (-e["decision_score"], e.get("media_key") or str(e["anilist_id"])))
    if surprise and ranked:
        # Stable, inspectable choice from eligible candidates, never an AI claim.
        index = int(hashlib.sha256(surprise.encode()).hexdigest()[:8], 16) % min(10, len(ranked))
        ranked.insert(0, ranked.pop(index))
    return ranked
