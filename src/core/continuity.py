"""Explicit cross-device positions. A handoff is never evidence of watching."""
import re

from .media import MediaKey
from .timeline import number

LABEL = re.compile(r"(?:\d{1,8}(?:\.\d{1,6})?|(?:OVA|OAD|SP|Special|Extra)(?:[. -]?\d{1,4})?)", re.I | re.ASCII)


def position(media, unit, timestamp, duration):
    if (not isinstance(media, str) or MediaKey.parse(media).key != media or
            not isinstance(unit, str) or not LABEL.fullmatch(unit) or
            not number(timestamp) or not number(duration) or not 0 <= timestamp < duration <= 86400):
        raise ValueError("A matched anime episode with a valid playback position is required.")
    return dict(media=media, unit=unit, timestamp=timestamp, duration=duration)


def validate_response(response, account):
    if (not isinstance(response, dict) or not isinstance(response.get("account"), str)
            or response["account"].casefold() != account.casefold() or "position" not in response
            or type(response.get("version")) is not int or not 0 <= response["version"] < 2**53):
        raise ValueError("Invalid handoff or account mismatch.")
    data = response["position"]
    if data is not None:
        if not isinstance(data, dict) or set(data) != {"media", "unit", "timestamp", "duration"}:
            raise ValueError("Invalid shared position.")
        data = position(**data)
    return {"version": response["version"], "position": data}
