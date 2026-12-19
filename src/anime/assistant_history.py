"""A bounded, revision-checked chat notebook in the active profile's private database."""
from contextlib import nullcontext
import json
import re

from ..core.private_store import MAX_DOCUMENT_BYTES, PrivateStore
from ..core.privacy import service_for
from ..credentials import redact_credentials
from .assistant import MAX_CARDS, card, question_text

MAX_CHATS = 16
MAX_TURNS = 16
DOCUMENT = ("assistant", "conversations")


def _turn(value):
    if (not isinstance(value, dict) or value.get("provider") not in ("Local", "Gemini")
            or value.get("source") not in ("Library", "AniList") or type(value.get("protected", False)) is not bool
            or type(value.get("at")) is not int or not 0 <= value["at"] < 2**32
            or not isinstance(value.get("cards"), list) or len(value["cards"]) > MAX_CARDS):
        raise ValueError("Invalid conversation")
    row = {k: value[k] for k in ("provider", "source", "at")}
    if "protected" in value:  # Keep the context-sharing restriction on legacy turns.
        row["protected"] = value["protected"]
    row["question"] = question_text(value["question"])
    for key in ("text", "notice"):
        text = value[key]
        if not isinstance(text, str) or len(text) > 4096 or text != redact_credentials(text):
            raise ValueError("Invalid conversation text")
        row[key] = text
    row["cards"] = [card(c) for c in value["cards"]]
    return row


def notebook(chats):
    """Newest conversation first; keep the active conversation when trimming by byte size."""
    result = []
    for chat in chats[:MAX_CHATS]:
        if not re.fullmatch("[a-f0-9]{32}", chat["id"]) or not isinstance(chat["turns"], list):
            raise ValueError("Invalid conversation identity")
        turns = [_turn(t) for t in chat["turns"][-MAX_TURNS:]]
        if turns:
            result.append({"id": chat["id"], "turns": turns})
    while len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()) > MAX_DOCUMENT_BYTES:
        if len(result) > 1:
            result.pop()
        elif len(result[0]["turns"]) > 1:
            result[0]["turns"].pop(0)
        else:
            raise ValueError("Conversation is too large")
    return result


def history(path, account, allowed, *, chats=None, revision=0):
    """Run off-thread. A switch, Incognito or storage conflict must never overwrite a notebook."""
    try:
        if not allowed():
            return {"cancelled": True}
        store = PrivateStore(path, account)
        service = service_for(path)
        if chats is None:
            if not store.allowed("history") or service and service.active(account):
                return {"cancelled": True}
            saved = store.get(*DOCUMENT)
            return {"chats": notebook(saved["body"]) if saved else [], "revision": saved["revision"] if saved else 0}
        body = notebook(chats)
        with service.lock if service else nullcontext():
            if not allowed() or not store.allowed("history") or service and service.active(account):
                return {"cancelled": True}
            if body:
                revision = store.put(*DOCUMENT, body, expected=revision)
            elif revision:
                store.delete(*DOCUMENT, expected=revision)
                revision = 0
        return {"chats": body, "revision": revision}
    except Exception:
        return {"error": "Chat history is unavailable or changed elsewhere. Reopen the page to reload."}
