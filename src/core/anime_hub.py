"""Account-local anime discovery and collections over existing snapshots."""
from collections import Counter, defaultdict
import hashlib
import json
import time

from ..anime.music import safe_link
from ..anime.taste import profile, trait_profile
from .media import MediaKey
from .media_identity import media_id
from .organization import is_anime_entry
from .timeline import coverage


def soundtrack_key(body):
    media = MediaKey.parse(body["media"])
    for key, bound in (("source", 2000), ("title", 300), ("type", 30), ("sequence", 30), ("collection", 80)):
        if not isinstance(body.get(key), str) or len(body[key]) > bound:
            raise ValueError("Invalid soundtrack metadata")
    if not safe_link(body["source"], provider_only=True) or not body["collection"].strip():
        raise ValueError("A named collection and AnimeThemes source are required")
    if any(type(body.get(k)) is not bool for k in ("adult", "spoiler")):
        raise ValueError("Missing soundtrack content flags")
    parts = [media.key, body["collection"], body["source"], body["type"], body["sequence"], body["title"]]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def save_soundtrack(store, anime, theme, collection):
    row = dict(media=MediaKey("ANIME", anime).key, source=theme["source"], title=theme["title"],
               type=theme["type"], sequence=str(theme.get("sequence") or ""), adult=theme["adult"],
               spoiler=theme["spoiler"], collection=collection.strip())
    identity = soundtrack_key(row)
    store.put("soundtracks", identity, row)
    return identity


def universe(library):
    """Inverted index: one edge per title and shared attribute, not title pairs."""
    groups = defaultdict(set)
    for row in library:
        for key, label in (("genres", "Genre"), ("studios", "Studio"), ("creators", "Creator")):
            for value in (row.get(key) or [])[:20]:
                if isinstance(value, str) and value.strip():
                    groups[(label, value.strip())].add(media_id(row))
    return sorted(((label, name, sorted(ids)) for (label, name), ids in groups.items() if len(ids) > 1),
                  key=lambda group: (-len(group[2]), group[0], group[1].casefold()))[:300]


def radar(library, now=None):
    now = time.time() if now is None else now
    result = []
    for row in library:
        episode = row.get("next_airing_episode") or row.get("next_episode")
        at = row.get("next_airing_at") or row.get("airing_at")
        if (type(episode) is not int or episode <= (row.get("progress") or 0)
                or type(at) not in (int, float) or not now-86400 <= at <= now+90*86400):
            continue
        identity = media_id(row)
        result.append(dict(media=identity, episode=episode, at=at, title=row.get("title") or "Anime",
                           source=f"https://anilist.co/anime/{identity}", provider="AniList"))
    return sorted(result, key=lambda row: (row["at"], row["media"]))


def snapshot(store, library, preferences, *, hide_adult=True, now=None):
    library = [entry for entry in library if is_anime_entry(entry) and media_id(entry)
               and not (hide_adult and entry.get("is_adult"))]
    titles = {media_id(row): row for row in library}
    enabled = (store.get("workspace", "achievements") or {}).get("body", {}).get("enabled") is True
    reactions, music = [], []
    for category, results in (("reactions", reactions), ("soundtracks", music)):
        for row in store.list(category, 500):
            body = row["body"]
            anime = MediaKey.parse(body["media"]).anilist_id
            if hide_adult and (body.get("adult") or anime not in titles):
                continue
            results.append(dict(body, anime=anime, identity=row["identity"], revision=row["revision"]))
    weights = profile(library, preferences)
    for row in reactions:
        score = row.get("rating")
        weight = (score-5)/5 if score is not None else 0
        for genre in titles.get(row["anime"], {}).get("genres") or []:
            weights[genre] += weight + int(row["favorite"])
    dna = [(key, round(weight, 2)) for key, weight in weights.most_common() if weight]
    signals = trait_profile(library, preferences)
    for kind, caption in (("tags", "Theme"), ("studios", "Studio"), ("source", "Source"), ("format", "Format")):
        matches = [(f"{caption} · {value}", round(score, 2)) for (field, value), score in signals.most_common()
                   if kind == field and score]
        dna.extend(matches[:8])
        dna.extend(item for item in matches[-3:] if item[1] < 0 and item not in dna)
    milestones = []
    if enabled and store.allowed("statistics"):
        complete = Counter()
        elapsed = 0
        with store.connect() as db:
            for record in db.execute("""SELECT body FROM documents WHERE owner=? AND collection='playback'
                                       ORDER BY updated DESC LIMIT 10000""", (store.owner,)):
                body = json.loads(record[0])
                if hide_adult and MediaKey.parse(body["media"]).anilist_id not in titles:
                    continue
                elapsed += body["elapsed"]
                if coverage(body) >= .9:
                    complete[body["media"]] += 1
        milestones = [("First full episode", sum(complete.values()), 1),
                      ("Ten stories", len(complete), 10), ("A day of anime", int(elapsed/3600), 24),
                      ("Encore", sum(complete.values()), 100)]
    return dict(titles=titles, dna=dna, universe=universe(library), radar=radar(library, now),
                achievements=milestones, enabled=enabled, reactions=reactions, music=music)
