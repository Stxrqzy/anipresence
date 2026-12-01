"""Manual collection assignment using revision-checked updates."""
from PySide6.QtWidgets import QInputDialog
from ..core.collections import Collections
from ..core.organization import Organization


def assign_collection(dialog, entries):
    # Small local documents, capped choices; writes still run in the editor worker.
    rows = [row for row in Organization(dialog.service().store).documents("collections")
            if row["body"]["mode"] == "manual"]
    if not rows:
        dialog.notice.setText("Create a manual collection in Collections first.")
        return
    labels = [row["body"]["name"]+" · "+row["identity"][:6] for row in rows]
    value, ok = QInputDialog.getItem(dialog, "Assign collection", "Collection", labels, editable=False)
    if ok and dialog.current_account():
        row = rows[labels.index(value)]
        body = dict(row["body"], members=sorted(set(row["body"]["members"]) | {e["media_key"] for e in entries}))
        dialog.write(lambda: (Collections(dialog.service().store).save(body, row["identity"], row["revision"]) and {}))
