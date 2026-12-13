"""Explainable local taste ranking; scores are affinity signals, not probabilities."""
import math
from collections import Counter
from ..core.media_identity import media_id
from datetime import date

DEFAULTS = {"genre": 100, "themes": 100, "studio": 70, "ratings": 100,
            "popularity": 40, "recency": 30, "length": 45, "diversity": 60}


def labels(entry, key):
    result = []
    for item in entry.get(key) or []:
        if isinstance(item, dict):
            if item.get("isAdult") or item.get("isMediaSpoiler"):
                continue
            item = item.get("name")
        if isinstance(item, str) and item:
            result.append(item[:60])
    return result


def strength(entry, prefs):
    status = entry.get("status")
    rating = float(entry.get("score") or 0)
    base = {"COMPLETED": 1.4, "CURRENT": .8, "REPEATING": 2, "DROPPED": -2,
            "PAUSED": -.25, "PLANNING": .15}.get(status, 0)
    if rating:
        base = base + ((rating-60)/20-base) * (prefs.get("weights", {}).get("ratings", 100)/100)
    if status == "DROPPED":
        return min(-1, base)
    return base + min(2, entry.get("repeat") or 0) + (2 if entry.get("favorite") else 0)


def traits(entry):
    for name in ("tags", "studios", "directors", "characters"):
        for value in labels(entry, name)[:10]:
            yield name, value
    for name in ("format", "source"):
        if entry.get(name):
            yield name, entry[name]
    for name, step in (("episodes", 13), ("duration", 15), ("season_year", 10)):
        if entry.get(name):
            yield name, entry[name] // step


def trait_profile(library, prefs):
    scores: Counter[tuple] = Counter()
    for kind in ("directors", "characters"):
        for value in labels(prefs.get("interests", {}), kind):
            scores[kind, value] += 5
    for entry in library:
        weight = strength(entry, prefs)
        for key in traits(entry):
            scores[key] += weight
    for item in prefs.get("feedback", {}).values():
        for key in traits(item):
            scores[key] += {"like": 2, "more": 3, "less": -3, "hide": -2}.get(item.get("vote"), 0)
    return scores


def profile(library, preferences=None):
    preferences=preferences or {}
    weights: Counter[str] = Counter()
    for entry in library:
        weight = strength(entry, preferences)
        for genre in entry.get("genres") or []:weights[genre]+=weight
    for genre in preferences.get("favorite_genres",[]):weights[genre]+=4
    for genre in preferences.get("avoid_genres",[]):weights[genre]-=6
    for feedback in (preferences.get("feedback") or {}).values():
        weight={"like":2,"more":3,"less":-3,"watched":0,"dismiss":0}.get(feedback.get("vote"),-2)
        for genre in feedback.get("genres") or []:weights[genre]+=weight
    return weights


def rank_candidates(entries,library,preferences=None,include_listed=False):
    preferences=preferences or {};weights=profile(library,preferences)
    factors = {k: max(0, min(200, v))/100 for k, v in
               (DEFAULTS | preferences.get("weights", {})).items() if isinstance(v, (float, int))}
    signals = trait_profile(library, preferences)
    avoid = {tag.casefold() for tag in preferences.get("avoid_tags", [])}
    excluded=set() if include_listed else {media_id(e) for e in library}
    feedback=preferences.get("feedback") or {};ranked=[]
    for entry in entries:
        identity=media_id(entry);vote=feedback.get(str(identity),{}).get("vote")
        if not identity or identity in excluded or vote in ("hide", "watched", "dismiss", "less"):continue
        if avoid.intersection(t.casefold() for t in labels(entry, "tags")):continue
        excluded.add(identity)
        genres=entry.get("genres") or []
        if set(genres)&set(preferences.get("avoid_genres",[])):continue
        score=sum(max(-5,min(5,weights[g])) for g in genres)/max(1,math.sqrt(len(genres)))
        score *= factors["genre"]
        score += factors["popularity"] * (min(3,math.log1p(entry.get("recommendation_weight") or 0)/2)
                                           + math.log1p(entry.get("popularity") or 0)/6)
        if entry.get("season_year"):
            score += factors["recency"] * max(-2, 1-(date.today().year-entry["season_year"])/10)
        matched = []
        for kind, value in traits(entry):
            factor = {"studios":"studio","episodes":"length","duration":"length",
                      "season_year":"recency"}.get(kind,"themes")
            delta = factors[factor] * max(-5, min(5, signals[kind,value])) / (3 if kind=="tags" else 5)
            score += delta
            if delta > 0 and kind in ("studios","tags","directors","characters"):
                matched.append((delta, value))
        score+=(float(entry.get("mean_score") or 60)-60)/25
        reasons=list(entry.get("taste_reasons") or [])
        favorites=sorted((g for g in genres if weights[g]>0),key=lambda g:weights[g],reverse=True)[:2]
        if favorites:reasons.insert(0,"Matches your taste in "+" & ".join(favorites))
        if matched:reasons.insert(0, "Shared interests: "+", ".join(v for _,v in sorted(matched, reverse=True)[:2]))
        if vote=="like":score+=4;reasons.insert(0,"You liked this recommendation")
        elif vote=="dislike":score-=4;reasons.insert(0,"Ranked lower because of your feedback")
        if not reasons:reasons=["Popular pick to help explore your taste"]
        ranked.append(dict(entry,affinity=round(score,2),taste_reasons=reasons,
                           suggestion_reason=" · ".join(reasons[:2])))
    ranked.sort(key=lambda e:(e["affinity"],e.get("mean_score") or 0),reverse=True)
    # Avoid filling the first screen with one genre when there are comparable alternatives.
    result: list[dict] = []
    seen: Counter[str] = Counter()
    while ranked and len(result) < 40:
        best=max(range(len(ranked)),key=lambda i:ranked[i]["affinity"]-factors["diversity"]*sum(seen[g] for g in (ranked[i].get("genres") or [])[:2]))
        entry=ranked.pop(best);result.append(entry);seen.update((entry.get("genres") or [])[:2])
    return result[:40]
