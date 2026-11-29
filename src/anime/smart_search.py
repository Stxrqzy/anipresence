"""Deterministic natural-language filters with visible interpretation."""
import re
from dataclasses import dataclass

GENRES = ("Slice of Life", "Sci-Fi", "Mahou Shoujo", "Action", "Adventure", "Comedy", "Drama",
          "Fantasy", "Horror", "Mecha", "Music", "Mystery", "Psychological", "Romance", "Sports",
          "Supernatural", "Thriller")


@dataclass(frozen=True)
class InterpretedQuery:
    filters: dict
    labels: tuple[str, ...]
    remainder: str


def interpret(text, kind="ANIME"):
    if kind not in {"ANIME", "MANGA"}:
        raise ValueError("Unknown media type")
    rest = " ".join(text.split())[:500]
    filters = {"media_type": kind, "sort": ["POPULARITY_DESC"]}
    labels = []
    def take(pattern, apply):
        nonlocal rest
        match = re.search(pattern, rest, re.I)
        if match:
            apply(match)
            rest = rest[:match.start()]+" "+rest[match.end():]
            return True
        return False
    for genre in GENRES:
        if take(r"\b(?:no|without|exclude)\s+"+re.escape(genre)+r"\b",
                lambda m, g=genre: filters.setdefault("exclude_genres", []).append(g)):
            labels.append("Exclude "+genre)
        elif "genre" not in filters and take(r"\b"+re.escape(genre)+r"\b",
                                            lambda m, g=genre: filters.update(genre=g)):
            labels.append("Genre: "+genre)
    if take(r"\b(?:completed|finished)\b", lambda m: filters.update(status="FINISHED")):
        labels.append("Publication: finished")
    if take(r"\b(?:ongoing|airing)\b", lambda m: filters.update(status="RELEASING")):
        labels.append("Publication: releasing")
    if take(r"\b(?:from|in|year)\s+((?:19|20)\d{2})\b", lambda m: filters.update(year=int(m[1]))):
        labels.append(f"Year: {filters['year']}")
    if take(r"\b(?:rated|score)\s+(10(?:\.0)?|\d(?:\.\d)?)\b\s*\+?", lambda m: filters.update(score=max(0, min(99, int(float(m[1])*10)-1)))):
        labels.append(f"Score: at least {(filters['score']+1)/10:g}/10")
    count_field, unit = ("episodes_max", "episodes") if kind == "ANIME" else ("chapters_max", "chapters")
    if take(r"\b(?:under|less than)\s+(\d{1,4})\s+"+unit+r"\b",
            lambda m: filters.update({count_field: max(0, int(m[1])-1)})):
        labels.append(f"Length: up to {filters[count_field]} {unit}")
    elif take(r"\bshort\b", lambda m: filters.update({count_field: 12 if kind == "ANIME" else 30})):
        labels.append(f"Short interpreted as ≤{filters[count_field]} {unit}")
    formats = (("movie", "MOVIE"), ("tv", "TV")) if kind == "ANIME" else (("novel", "NOVEL"), ("one-shot", "ONE_SHOT"))
    for word, value in formats:
        if take(r"\b"+word+r"s?\b", lambda m, v=value: filters.update(format=v)):
            labels.append("Format: "+value)
            break
    if kind == "MANGA":
        for word, country in (("manhwa", "KR"), ("manhua", "CN")):
            if take(r"\b"+word+r"\b", lambda m, c=country: filters.update(country=c)):
                labels.append("Origin: "+country)
    rest = re.sub(r"\b(?:find|show me|recommend|please|anime|manga)\b", " ", rest, flags=re.I)
    rest = " ".join(rest.strip(" ,").split())
    if rest:
        filters["search"] = rest; filters["sort"] = ["SEARCH_MATCH"]
        labels.append("Title search: "+rest)
    return InterpretedQuery(filters, tuple(labels), rest)
