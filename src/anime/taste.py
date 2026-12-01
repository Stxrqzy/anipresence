"""Explainable local taste ranking; scores are affinity signals, not probabilities."""
import math
from collections import Counter
from ..core.media_identity import media_id


def profile(library, preferences=None):
    preferences=preferences or {}
    weights=Counter()
    for entry in library:
        status=entry.get("status")
        rating=float(entry.get("score") or 0)
        weight=(rating-60)/20 if rating else {"COMPLETED":1.4,"CURRENT":.8,"REPEATING":2,"DROPPED":-2}.get(status,0)
        if status=="DROPPED":weight=min(-1,weight)
        for genre in entry.get("genres") or []:weights[genre]+=weight
    for genre in preferences.get("favorite_genres",[]):weights[genre]+=4
    for genre in preferences.get("avoid_genres",[]):weights[genre]-=6
    for feedback in (preferences.get("feedback") or {}).values():
        weight=2 if feedback.get("vote")=="like" else -2
        for genre in feedback.get("genres") or []:weights[genre]+=weight
    return weights


def rank_candidates(entries,library,preferences=None,include_listed=False):
    preferences=preferences or {};weights=profile(library,preferences)
    excluded=set() if include_listed else {media_id(e) for e in library}
    feedback=preferences.get("feedback") or {};ranked=[]
    for entry in entries:
        identity=media_id(entry);vote=feedback.get(str(identity),{}).get("vote")
        if identity in excluded or vote=="hide":continue
        genres=entry.get("genres") or []
        if set(genres)&set(preferences.get("avoid_genres",[])):continue
        score=sum(max(-5,min(5,weights[g])) for g in genres)/max(1,math.sqrt(len(genres)))
        score+=min(3,math.log1p(entry.get("recommendation_weight") or 0)/2)
        score+=(float(entry.get("mean_score") or 60)-60)/25
        reasons=list(entry.get("taste_reasons") or [])
        favorites=sorted((g for g in genres if weights[g]>0),key=lambda g:weights[g],reverse=True)[:2]
        if favorites:reasons.insert(0,"Matches your taste in "+" & ".join(favorites))
        if vote=="like":score+=4;reasons.insert(0,"You liked this recommendation")
        elif vote=="dislike":score-=4;reasons.insert(0,"Ranked lower because of your feedback")
        if not reasons:reasons=["Popular pick to help explore your taste"]
        ranked.append(dict(entry,affinity=round(score,2),taste_reasons=reasons,
                           suggestion_reason=" · ".join(reasons[:2])))
    ranked.sort(key=lambda e:(e["affinity"],e.get("mean_score") or 0),reverse=True)
    # Avoid filling the first screen with one genre when there are comparable alternatives.
    result=[];seen=Counter()
    while ranked and len(result) < 40:
        best=max(range(len(ranked)),key=lambda i:ranked[i]["affinity"]-.6*sum(seen[g] for g in (ranked[i].get("genres") or [])[:2]))
        entry=ranked.pop(best);result.append(entry);seen.update((entry.get("genres") or [])[:2])
    return result[:40]
