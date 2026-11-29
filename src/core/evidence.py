"""Private, cited episode classifications and exact adaptation spans."""
from .media import MediaKey, ReadingPosition
from .reading import safe_reading_url
from .private_store import PrivateStore

CLASSIFICATIONS = ("unknown", "canon", "filler", "mixed", "recap", "anime-original")


def validate_span(value):
    if not isinstance(value, dict):
        raise ValueError("Invalid evidence entry")
    kind = value.get("kind")
    if kind not in {"classification", "adaptation"}:
        raise ValueError("Choose a classification or adaptation span")
    first, last = value.get("first"), value.get("last")
    if type(first) is not int or type(last) is not int or not 1 <= first <= last <= 100000:
        raise ValueError("Enter a valid inclusive episode range")
    source = value.get("source", "")
    if not safe_reading_url(source):
        raise ValueError("A source URL is required; unknown coverage must not be guessed")
    note = value.get("note", "")
    if not isinstance(note, str) or len(note) > 2000:
        raise ValueError("Evidence notes must be at most 2000 characters")
    result = {"kind": kind, "first": first, "last": last, "source": source, "note": note,
              "confidence": "user-cited"}
    if kind == "classification":
        category = value.get("category")
        if category not in CLASSIFICATIONS:
            raise ValueError("Invalid episode classification")
        result["category"] = category
    else:
        target = MediaKey.parse(value.get("target", ""))
        if target.kind.value != "MANGA":
            raise ValueError("Adaptation targets must be manga, manhwa, manhua or novels")
        start, end = ReadingPosition(value.get("chapter_start", "")), ReadingPosition(value.get("chapter_end", ""))
        if not start.chapter or not end.chapter:
            raise ValueError("Both exact chapter labels are required")
        if start.chapter_number is not None and end.chapter_number is not None and start.chapter_number > end.chapter_number:
            raise ValueError("The chapter range is reversed")
        result.update(target=target.key, chapter_start=start.chapter, chapter_end=end.chapter)
    return result


class Evidence:
    def __init__(self, path, account):
        self.store = PrivateStore(path, account)

    def load(self, identity):
        return self.store.get("evidence", MediaKey("ANIME", identity).key)

    def save(self, identity, rows, expected):
        if not isinstance(rows, list) or len(rows) > 1000:
            raise ValueError("At most 1000 source entries per title")
        return self.store.put("evidence", MediaKey("ANIME", identity).key,
                              {"spans": [validate_span(row) for row in rows]}, expected=expected)


def episode_evidence(rows, number):
    """Return conflicting claims separately; never choose a source by guesswork."""
    return [row for row in rows if row["first"] <= number <= row["last"]]
