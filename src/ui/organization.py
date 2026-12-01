"""Shared organization workspace: local queue, collections and backlog."""
import time
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QSpinBox, QTableWidget, QVBoxLayout, QWidget)

from .workspace_widgets import AccountDialog
from .tasks import LatestTask
from .quick_search import SearchResultDelegate
from ..core.private_store import PrivateStore
from ..core.organization import Organization, plan_session, queue_rules
from ..core.workspace import build_workspace
from ..core.collections import Collections, FIELDS, OPERATORS, collection_entries, validate_collection


class CollectionEditor(QDialog):
    def __init__(self, parent, value=None):
        super().__init__(parent)
        self.setWindowTitle("Collection rules")
        self.resize(650, 480)
        self.value = value or {}
        body = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(self.value.get("name", ""))
        self.description = QLineEdit(self.value.get("description", ""))
        self.icon = QLineEdit(self.value.get("icon", "")); self.icon.setMaxLength(8)
        self.color = QLineEdit(self.value.get("color", "")); self.color.setPlaceholderText("#7c5cff")
        self.mode = QComboBox(); self.mode.addItems(["smart", "manual"])
        self.mode.setCurrentText(self.value.get("mode", "smart"))
        self.join = QComboBox(); self.join.addItems(["all", "any"])
        self.sort = QComboBox(); self.sort.addItems(["title", *FIELDS])
        self.sort.setCurrentText(self.value.get("sort", "title"))
        self.descending = QCheckBox("Descending"); self.descending.setChecked(self.value.get("descending", False))
        self.pinned = QCheckBox("Pin to Home"); self.pinned.setChecked(self.value.get("pinned", False))
        for label, widget in (("Name", self.name), ("Description", self.description), ("Icon", self.icon),
                              ("Color", self.color), ("Mode", self.mode), ("Match conditions", self.join),
                              ("Sort", self.sort), ("", self.descending), ("", self.pinned)):
            widget.setAccessibleName(label or widget.text())
            form.addRow(label, widget)
        body.addLayout(form)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Field", "Operator", "Value", "Exclude"])
        self.table.horizontalHeader().setStretchLastSection(True)
        body.addWidget(self.table, 1)
        controls = QHBoxLayout()
        controls.addWidget(AccountDialog.button("Add condition", self.add_rule))
        controls.addWidget(AccountDialog.button("Remove condition", lambda: self.table.removeRow(self.table.currentRow())))
        body.addLayout(controls)
        self.error = QLabel(); self.error.setWordWrap(True); body.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.validate); buttons.rejected.connect(self.reject); body.addWidget(buttons)
        rule = self.value.get("rule") or {"group": "all", "rules": []}
        included = rule
        excluded = []
        if rule.get("group") == "all" and rule.get("rules") and rule["rules"][0].get("group") in {"all", "any"}:
            included = rule["rules"][0]
            excluded = [child["rules"][0] for child in rule["rules"][1:] if child.get("group") == "not"]
        self.join.setCurrentText(included.get("group", "all"))
        for child in included.get("rules", []):
            self.add_rule(child)
        for child in excluded:
            self.add_rule(child, True)

    def add_rule(self, rule=None, excluded=False):
        rule = rule if isinstance(rule, dict) else {}
        row = self.table.rowCount(); self.table.insertRow(row)
        field = QComboBox(); field.addItems(list(FIELDS)); field.setCurrentText(rule.get("field", "status"))
        op = QComboBox(); op.addItems(sorted(OPERATORS)); op.setCurrentText(rule.get("op", "eq"))
        value = QLineEdit(str(rule.get("value", "")))
        exclude = QCheckBox(); exclude.setChecked(excluded)
        for column, widget in enumerate((field, op, value, exclude)):
            widget.setAccessibleName(f"Condition {row+1} "+("field", "operator", "value", "exclude")[column])
            self.table.setCellWidget(row, column, widget)

    def validate(self):
        try:
            included, excluded = [], []
            for row in range(self.table.rowCount()):
                field, op, raw = (self.table.cellWidget(row, i) for i in range(3))
                value = raw.text().strip()
                if FIELDS[field.currentText()] == "bool" or op.currentText() == "exists":
                    if value.lower() not in {"true", "false"}:
                        raise ValueError("Boolean conditions use true or false")
                    value = value.lower() == "true"
                elif FIELDS[field.currentText()] == "number":
                    value = float(value)
                condition = {"field": field.currentText(), "op": op.currentText(), "value": value}
                (excluded if self.table.cellWidget(row, 3).isChecked() else included).append(condition)
            rule = {"group": "all", "rules": [{"group": self.join.currentText(), "rules": included},
                                             *({"group": "not", "rules": [r]} for r in excluded)]}
            self.value = validate_collection(dict(self.value, name=self.name.text(), description=self.description.text(),
                icon=self.icon.text(), color=self.color.text(), mode=self.mode.currentText(), rule=rule,
                sort=self.sort.currentText(), descending=self.descending.isChecked(), pinned=self.pinned.isChecked()))
            self.accept()
        except (ValueError, TypeError) as exc:
            self.error.setText(str(exc))


class OrganizationDialog(AccountDialog):
    def __init__(self, owner, page="Queue", add_entry=None):
        super().__init__(owner, "Your workspace")
        self.path = owner.controller.reading_tracker.path
        self.snapshot = {}; self.load_id = 0; self.add_entry = add_entry; self.rendering = False
        bar = QHBoxLayout()
        self.page = QComboBox(); self.page.addItems(["Queue", "Collections", "Backlog"])
        self.page.setCurrentText(page); self.page.setAccessibleName("Workspace view")
        self.kind = QComboBox(); self.kind.addItems(["Combined", "ANIME", "MANGA"])
        self.kind.setAccessibleName("Media type")
        self.search = QLineEdit(); self.search.setPlaceholderText("Search your workspace")
        bar.addWidget(self.page); bar.addWidget(self.kind); bar.addWidget(self.search, 1)
        self.body.addLayout(bar)
        self.collections = QComboBox(); self.collections.setAccessibleName("Collection")
        self.body.addWidget(self.collections)
        self.results = QListWidget(); self.results.setUniformItemSizes(True)
        self.results.setItemDelegate(SearchResultDelegate(self))
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.results.itemActivated.connect(self.open_selected)
        self.results.currentItemChanged.connect(self.describe)
        self.results.model().rowsMoved.connect(self.reordered)
        self.body.addWidget(self.results, 1)
        owner._images.ready.connect(self.results.viewport().update)
        self.explanation = QLabel(); self.explanation.setWordWrap(True); self.explanation.setTextFormat(Qt.PlainText)
        self.body.addWidget(self.explanation)
        self.actions = QComboBox(); self.actions.setAccessibleName("Selected entry action")
        row = QHBoxLayout()
        row.addWidget(self.actions, 1)
        row.addWidget(self.button("Apply", self.apply_action))
        row.addWidget(self.button("Open title", self.open_selected))
        row.addWidget(self.button("Refresh", self.load))
        self.body.addLayout(row)
        row = QHBoxLayout()
        self.budget = QSpinBox(); self.budget.setRange(1, 1440); self.budget.setValue(60); self.budget.setSuffix(" min")
        self.budget.setAccessibleName("Session duration")
        self.preset = QComboBox(); self.preset.addItems(["15 minutes", "30 minutes", "1 hour", "2 hours", "Custom"])
        self.preset.setCurrentIndex(2)
        self.preset.currentIndexChanged.connect(lambda index: self.budget.setValue((15, 30, 60, 120)[index]) if index < 4 else None)
        row.addWidget(self.preset); row.addWidget(self.budget)
        row.addWidget(self.button("Plan session", self.plan))
        row.addWidget(self.button("Help me choose", lambda: owner._open_smart_search()))
        self.body.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(self.menu_button("Workspace options", [
            ("Queue rules", self.edit_rules), ("New collection", self.new_collection),
            ("Edit collection", self.edit_collection)]))
        row.addStretch(); row.addWidget(self.button("Close", self.accept))
        self.body.addLayout(row)
        self.task = LatestTask(self); self.task.completed.connect(self.loaded)
        self.writer = LatestTask(self); self.writer.completed.connect(self.written)
        self.page.currentTextChanged.connect(self.render)
        self.kind.currentTextChanged.connect(self.render); self.search.textChanged.connect(self.render)
        self.collections.currentIndexChanged.connect(self.render)
        self.finished.connect(lambda: self.task.cancel_pending())
        self.refresh_timer = QTimer(self); self.refresh_timer.setInterval(30_000)
        self.refresh_timer.timeout.connect(lambda: self.load() if self.isVisible() else None)
        self.refresh_timer.start(); self.finished.connect(self.refresh_timer.stop)
        owner.bridge.library_loaded.connect(lambda *_: QTimer.singleShot(0, self.load) if self.isVisible() else None)
        self.load()

    def service(self):
        return Organization(PrivateStore(self.path, self.account))

    def load(self):
        if not self.current_account():
            return
        self.load_id += 1
        anime = [dict(e) for e in self.owner._library_modern.entries]
        controller = self.owner.controller
        log, recent = controller.watchlog, controller.recent
        hide = self.owner.cfg.data.hide_adult_content
        saved_orders = {key.split(":", 1)[1]: list(value) for key, value in self.owner.cfg.data.franchise_orders.items()
                        if key.startswith(self.account.casefold()+":")}
        self.notice.setText("Loading your local workspace…")
        def work():
            service = self.service()
            if self.add_entry:
                service.add(self.add_entry, str(self.add_entry.get("episode") or self.add_entry.get("chapter") or ""))
                self.add_entry = None
            corrections = {e["anilist_id"]: log.progress_edit(e["anilist_id"]) for e in anime if e.get("anilist_id")}
            return build_workspace(service.store, anime, log.history(recent.items()), hide_adult=hide,
                                   corrections=corrections, saved_orders=saved_orders)
        self.task.submit(self.load_id, work)

    def loaded(self, token, result):
        if token != self.load_id or not self.current_account():
            return
        if result.get("error"):
            self.notice.setText(result["error"]); return
        self.snapshot = result
        selected = getattr(self, "requested_collection", None) or self.collections.currentData()
        self.requested_collection = None
        self.collections.blockSignals(True); self.collections.clear()
        for row in result["collections"]:
            self.collections.addItem((row["body"].get("icon") or "")+" "+row["body"]["name"], row["identity"])
        self.collections.setCurrentIndex(max(0, self.collections.findData(selected)))
        self.collections.blockSignals(False)
        self.render()

    def collection(self):
        return next((row for row in self.snapshot.get("collections", []) if row["identity"] == self.collections.currentData()), None)

    def render(self, *_):
        self.rendering = True
        page = self.page.currentText()
        self.collections.setVisible(page == "Collections")
        if page == "Collections":
            collection = self.collection()
            rows = collection_entries(collection["body"], self.snapshot.get("entries", [])) if collection else []
            actions = ["Add to queue", "Add selected to manual collection", "Remove selected from collection"]
        elif page == "Backlog":
            rows = self.snapshot.get("backlog", [])
            actions = ["Add to queue", "Prioritize title", "Snooze title 7 days", "Exclude title", "Restore excluded/snoozed titles"]
        else:
            rows = self.snapshot.get("queue", [])
            actions = ["Pin / unpin", "Prioritize", "Postpone 7 days", "Done in queue", "Remove from queue", "Restore hidden queue entries", "Add library title"]
        old = self.actions.currentText(); self.actions.clear(); self.actions.addItems(actions)
        if old in actions:
            self.actions.setCurrentText(old)
        rows = [e for e in rows if (self.kind.currentText() == "Combined" or e.get("media_type") == self.kind.currentText())
                and self.search.text().casefold() in e.get("title", "").casefold()]
        self.visible_entries = rows
        self.results.clear()
        for entry in rows[:200]:
            minutes = entry.get("minutes")
            label = (("Chapter " if entry.get("media_type") == "MANGA" else "Episode ")+str(entry.get("unit"))
                     if entry.get("unit") else entry.get("status", ""))
            if minutes:
                label += f" · {'~' if entry.get('time_estimated') else ''}{minutes:g} min"
            entry = dict(entry, search_source=label)
            item = QListWidgetItem(entry.get("title", ""))
            item.setData(Qt.UserRole, entry)
            item.setToolTip("\n".join(entry.get("reasons") or entry.get("backlog_reasons") or []))
            self.results.addItem(item)
        self.results.setDragDropMode(QAbstractItemView.InternalMove if page == "Queue" and len(rows) <= 200 else QAbstractItemView.NoDragDrop)
        self.notice.setText(f"{len(rows)} entries"+(" · first 200 shown; narrow your search" if len(rows) > 200 else "")+
                            (" · drag to reorder · queue completion does not change AniList" if page == "Queue" else ""))
        if not rows:
            self.notice.setText("Nothing here yet. Add a library title, adjust rules, or create a collection.")
        self.rendering = False
        if rows:
            self.results.setCurrentRow(0)
        else:
            self.explanation.clear()

    def selected(self):
        item = self.results.currentItem()
        return item.data(Qt.UserRole) if item else None

    def describe(self, *_):
        entry = self.selected()
        if entry:
            reasons = entry.get("reasons") or entry.get("backlog_reasons") or ["Matches this collection's saved rules"]
            self.explanation.setText("\n".join(reasons)+
                ("\nReading time is your configured estimate." if entry.get("time_estimated") else ""))

    def write(self, work):
        if not self.current_account() or self.writer.running:
            self.notice.setText("Wait for the current change to finish."); return
        self.writer.submit(self.generation, work)

    def written(self, token, result):
        if token != self.owner.controller._account_generation:
            return
        if isinstance(result, dict) and result.get("error"):
            self.notice.setText(result["error"])
        else:
            self.load()

    def reordered(self, *_):
        if not self.rendering:
            ids = [self.results.item(i).data(Qt.UserRole)["queue_id"] for i in range(self.results.count())]
            self.write(lambda: self.service().reorder(ids))

    def open_selected(self, *_):
        entry = self.selected()
        if entry and self.current_account():
            if entry.get("unit") and entry.get("media_type") == "ANIME":
                entry = dict(entry, episode=int(entry["unit"]))
            self.accept(); self.owner._open_anime(entry)

    def apply_action(self):
        action, entry = self.actions.currentText(), self.selected()
        if action == "Add library title":
            entries = self.snapshot.get("entries", [])
            labels = [f"{e['title']} · {e['media_type']} · {e['anilist_id']}" for e in entries]
            value, ok = QInputDialog.getItem(self, "Add to queue", "Library title", labels, editable=False)
            if ok and value in labels:
                entry = entries[labels.index(value)]
                unit, ok = QInputDialog.getText(self, "Queue position", "Episode or exact chapter label",
                                               text=str(entry.get("chapter") or int(entry.get("progress") or 0)+1))
                if ok:
                    self.write(lambda: self.service().add(entry, unit))
            return
        if action.startswith("Restore "):
            collection = "library_meta" if "titles" in action else "queue_controls"
            def restore():
                store = self.service().store
                for row in self.service().documents(collection):
                    body = dict(row["body"])
                    for key in ("snoozed_until", "removed", "done", "excluded"):
                        body.pop(key, None)
                    store.put(collection, row["identity"], body, expected=row["revision"])
            self.write(restore); return
        if not entry:
            return
        if action == "Add to queue":
            self.write(lambda: self.service().add(entry)); return
        if "manual collection" in action or action == "Remove selected from collection":
            collections = [r for r in self.snapshot.get("collections", []) if r["body"]["mode"] == "manual"]
            selected = self.collection() if action.startswith("Remove") else None
            if not selected:
                value, ok = QInputDialog.getItem(self, "Manual collection", "Collection",
                                               [r["body"]["name"] for r in collections], editable=False)
                selected = next((r for r in collections if r["body"]["name"] == value), None) if ok else None
            if selected and selected["body"]["mode"] == "manual":
                body = dict(selected["body"]); members = set(body["members"])
                members.discard(entry["media_key"]) if action.startswith("Remove") else members.add(entry["media_key"])
                body["members"] = sorted(members)
                self.write(lambda: Collections(self.service().store).save(body, selected["identity"], selected["revision"]))
            return
        if self.page.currentText() == "Backlog":
            def update_title():
                store = self.service().store
                old = store.get("library_meta", entry["media_key"])
                changes = {"priority": 3} if action.startswith("Prioritize") else (
                          {"excluded": True} if action.startswith("Exclude") else {"snoozed_until": time.time()+7*86400})
                store.put("library_meta", entry["media_key"], dict(old["body"] if old else {}, **changes),
                          expected=old["revision"] if old else 0)
            self.write(update_title)
        else:
            changes = {"Pin / unpin": {"pinned": not entry.get("pinned")},
                       "Prioritize": {"priority": 3}, "Postpone 7 days": {"snoozed_until": time.time()+7*86400},
                       "Done in queue": {"done": True}, "Remove from queue": {"removed": True}}[action]
            self.write(lambda: self.service().control(entry["queue_id"], **changes))

    def plan(self):
        result = plan_session(self.visible_entries, self.budget.value())
        titles = "\n".join(e["title"]+" · "+str(e.get("unit", "")) for e in result["entries"])
        QMessageBox.information(self, "Your session",
            (titles or "No entries with a suitable known duration.")+
            f"\n\n{result['minutes']:g} minutes · {result['unused']:g} minutes spare"
            +("\nIncludes labeled reading-time estimates." if result["estimated"] else "")+
            f"\n{result['unknown']} entries have unknown duration and were omitted.")

    def edit_rules(self):
        dialog = QDialog(self); dialog.setWindowTitle("Queue generation rules")
        form = QFormLayout(dialog); values = self.snapshot.get("rules") or queue_rules()
        controls = {}
        for key, value in values.items():
            if type(value) is bool:
                widget = QCheckBox(); widget.setChecked(value)
            elif type(value) is int:
                widget = QSpinBox(); widget.setRange(1, 180 if key == "reading_minutes" else 3650); widget.setValue(value)
            else:
                widget = QComboBox(); widget.addItems(["automatic", "manual"]); widget.setCurrentText(value)
            widget.setAccessibleName(key.replace("_", " "))
            form.addRow(key.replace("_", " ").title(), widget); controls[key] = widget
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); form.addRow(buttons)
        if dialog.exec():
            rules = {k: w.isChecked() if isinstance(w, QCheckBox) else w.value() if isinstance(w, QSpinBox)
                     else w.currentText() for k, w in controls.items()}
            self.write(lambda: self.service().store.put("workspace", "queue", queue_rules(rules)))
        dialog.deleteLater()

    def new_collection(self):
        self.edit_collection(new=True)

    def edit_collection(self, new=False):
        row = None if new else self.collection()
        if not new and not row:
            return
        dialog = CollectionEditor(self, row["body"] if row else None)
        if dialog.exec():
            body = dialog.value
            self.write(lambda: Collections(self.service().store).save(body, row["identity"] if row else None,
                                                                     row["revision"] if row else 0))
            self.page.setCurrentText("Collections")
        dialog.deleteLater()
