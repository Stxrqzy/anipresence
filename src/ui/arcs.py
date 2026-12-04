"""Shared, on-demand TMDB story-arc navigation for all details layouts."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QPushButton,
                               QLabel, QTreeWidget, QTreeWidgetItem)
from ..core.media_identity import media_id
from ..core.private_store import account_key


class ArcNavigator(QWidget):
    def __init__(self, details):
        super().__init__()
        self.details = details
        self.document = None; self.key = None; self.rows = []; self.state = {}
        self.selected_id = None; self.expanded = set(); self.connected = False
        self.current_episode = None
        body = QVBoxLayout(self); body.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        self.mode = QComboBox(); self.mode.addItems(["Episode list", "Story arcs"])
        self.mode.currentIndexChanged.connect(self.changed)
        self.reload = QPushButton("Refresh arcs")
        self.reload.clicked.connect(lambda: self.refresh(force=True))
        bar.addWidget(self.mode); bar.addWidget(self.reload); bar.addStretch()
        body.addLayout(bar)
        self.notice = QLabel(); self.notice.setWordWrap(True); self.notice.setTextFormat(Qt.PlainText)
        body.addWidget(self.notice)
        self.tree = QTreeWidget(); self.tree.setHeaderLabels(["Story arc / episode", "Episodes", "Progress"])
        self.tree.setMinimumHeight(140); self.tree.setMaximumHeight(290)
        self.tree.setAccessibleName("TMDB story arcs")
        self.tree.itemSelectionChanged.connect(self.selected)
        self.tree.itemExpanded.connect(self.expand)
        self.tree.itemCollapsed.connect(lambda item: self.expanded.discard(item.data(0, Qt.UserRole)))
        body.addWidget(self.tree)
        buttons = QHBoxLayout()
        self.previous = QPushButton("Previous arc"); self.next = QPushButton("Next arc")
        self.previous.clicked.connect(lambda: self.move(-1)); self.next.clicked.connect(lambda: self.move(1))
        buttons.addWidget(self.previous); buttons.addWidget(self.next); buttons.addStretch()
        body.addLayout(buttons)
        from .details import Artwork
        self.art = Artwork(); self.art.setFixedSize(160, 90); body.addWidget(self.art)
        self.description = QLabel(); self.description.setWordWrap(True); self.description.setTextFormat(Qt.PlainText)
        body.addWidget(self.description)
        self.hide()

    def refresh(self, force=False):
        d = self.details; w = d.window()
        if not self.connected:
            w.bridge.artwork_ready.connect(self.metadata_ready)
            self.connected = True
        key = (w.controller._account_generation, media_id(d.entry))
        changed = key != self.key
        if changed:
            self.key = key; self.selected_id = None; self.expanded.clear()
            self.mode.blockSignals(True)
            grouped = w.cfg.data.episode_views.get(account_key(w.controller.active_anilist_account)) == "grouped"
            self.mode.setCurrentIndex(int(grouped)); self.mode.blockSignals(False)
        self.state = d.episode_state()
        target = int(d.entry.get("episode") or self.state.get("progress", 0)+1)
        if target != self.current_episode:
            self.selected_id = None
        self.current_episode = target
        self.document = w.controller.arcs.get(d.entry, refresh=force)
        self.render()

    def metadata_ready(self):
        d = self.details; w = d.window()
        if self.key != (w.controller._account_generation, media_id(d.entry)):
            return
        doc = w.controller.arcs.get(d.entry)
        if doc != self.document:
            self.document = doc
            self.state = d.episode_state()
            self.render()

    def changed(self):
        w = self.details.window()
        prefs = dict(w.cfg.data.episode_views)
        prefs[account_key(w.controller.active_anilist_account)] = "grouped" if self.mode.currentIndex() else "list"
        w.cfg.set(episode_views=prefs)
        self.render()

    def hidden(self, field, arc):
        from .spoilers import policy
        episode = (arc["artwork"].get("episode") if field == "arc_art" else None) or min(arc["episode_numbers"])
        ref = dict(self.details.entry, episode=episode, progress=self.state.get("progress", 0))
        if self.state.get("episodes", {}).get(episode, {}).get("watched"):
            ref["progress"] = episode
        return policy(self.details.window()).hides(field, ref, revealed=self.details.spoiler_reveal.isChecked())

    def render(self):
        d = self.details; w = d.window()
        d._arc_numbers = None
        available = bool(self.document and self.document.get("arcs"))
        self.setVisible(available)
        if not available:
            self.rows = []
            self.tree.clear(); self.art.hide(); self.description.clear()
            # Remove a previous title's grouped selection even when this one has no arcs.
            self.repage()
            return
        self.rows = self.document["arcs"]
        if not (d.entry.get("episodes") or d.entry.get("episodes_total")):
            d.episode_count = max(d.episode_count, max(n for a in self.rows for n in a["episode_numbers"]))
        grouped = self.mode.currentIndex() == 1
        self.tree.setVisible(grouped); self.previous.setVisible(grouped); self.next.setVisible(grouped)
        completed = sum(w.controller.arcs.completion(a, self.state)["complete"] for a in self.rows)
        self.notice.setText(f"Story arcs · TMDB · {completed}/{len(self.rows)} arcs completed" +
                            (" · Cached metadata; refresh pending" if self.document.get("stale") else ""))
        self.notice.setToolTip("TMDB Episode Groups · type 5. Only confidently mapped episodes are grouped.")
        self.tree.blockSignals(True); self.tree.clear()
        target = int(d.entry.get("episode") or self.state.get("progress", 0)+1)
        active = next((a for a in self.rows if target in a["episode_numbers"]), None)
        selected = self.selected_id or (active["id"] if active else "unclassified")
        if grouped:
            root = QTreeWidgetItem(self.tree, [d.entry.get("title") or "Series"])
            chosen = None
            for index, arc in enumerate(self.rows):
                stats = w.controller.arcs.completion(arc, self.state)
                name = f"Arc {index+1}" if self.hidden("arc_name", arc) else arc["name"]
                status = "Completed" if stats["complete"] else "Watching" if active is arc else "In progress" if stats["watched"] else "Upcoming"
                span = ", ".join(str(a) if a == b else f"{a}–{b}" for a, b in arc["ranges"])
                percentage = f" · {stats['percentage']:g}%" if stats["percentage"] is not None else " · partial mapping"
                item = QTreeWidgetItem(root, [name, f"{span} · {arc['count']} eps",
                    f"{stats['watched']}/{stats['mapped_count']}{percentage} · {stats['remaining']} remaining · {status}"])
                item.setData(0, Qt.UserRole, arc["id"])
                item.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
                if arc["id"] in self.expanded or (self.selected_id is None and active is arc):
                    self.populate(item, arc); item.setExpanded(True); self.expanded.add(arc["id"])
                if arc["id"] == selected:
                    chosen = item
            covered = {n for a in self.rows for n in a["episode_numbers"]}
            missing = [n for n in range(1, d.episode_count+1) if n not in covered]
            self.unclassified = missing
            if missing:
                item = QTreeWidgetItem(root, ["Episodes without arc metadata", str(len(missing)), ""])
                item.setData(0, Qt.UserRole, "unclassified")
                if selected == "unclassified": chosen = item
            root.setExpanded(True)
            if chosen:
                self.tree.setCurrentItem(chosen)
                self.selected_id = chosen.data(0, Qt.UserRole)
            elif self.rows:
                self.selected_id = self.rows[0]["id"]
                self.tree.setCurrentItem(root.child(0))
            d._arc_numbers = self.numbers(self.selected_id)
            self.tree.resizeColumnToContents(0)
        self.tree.blockSignals(False)
        self.repage()

    def numbers(self, identity):
        if identity == "unclassified":
            return getattr(self, "unclassified", [])
        return next((a["episode_numbers"] for a in self.rows if a["id"] == identity), None)

    def populate(self, item, arc, offset=0):
        if item.childCount() and offset == 0:
            return
        for ep in arc["episodes"][offset:offset+40]:
            label = f"Episode {ep['anilist_episode']}"
            from .spoilers import policy
            ref = dict(self.details.entry, episode=ep["anilist_episode"], progress=self.state.get("progress", 0))
            if ep["title"] and not policy(self.details.window()).hides("episode_title", ref,
                                                                   revealed=self.details.spoiler_reveal.isChecked()):
                label += " · "+ep["title"]
            child = QTreeWidgetItem(item, [label])
            child.setData(0, Qt.UserRole, ("episode", arc["id"], ep["anilist_episode"]))
        if offset+40 < len(arc["episodes"]):
            child = QTreeWidgetItem(item, ["More episodes…"])
            child.setData(0, Qt.UserRole, ("more", arc["id"], offset+40))

    def expand(self, item):
        identity = item.data(0, Qt.UserRole)
        arc = next((a for a in self.rows if a["id"] == identity), None)
        if arc:
            self.expanded.add(identity); self.populate(item, arc)

    def selected(self):
        item = self.tree.currentItem()
        identity = item.data(0, Qt.UserRole) if item else None
        target = None
        if isinstance(identity, (tuple, list)):
            kind, arc_id, number = identity
            if kind == "more":
                parent = item.parent()
                parent.takeChild(parent.indexOfChild(item))
                arc = next(a for a in self.rows if a["id"] == arc_id)
                self.populate(parent, arc, number)
                return
            identity, target = arc_id, number
        numbers = self.numbers(identity)
        if numbers is None:
            return
        self.selected_id = identity; self.details._arc_numbers = numbers
        self.repage(target)

    def move(self, direction):
        ids = [a["id"] for a in self.rows]
        if self.selected_id in ids:
            index = ids.index(self.selected_id)+direction
            if 0 <= index < len(ids):
                self.selected_id = ids[index]; self.render()

    def repage(self, target=None):
        d = self.details
        if not hasattr(d, "episode_count"):
            return
        numbers = d._arc_numbers if d._arc_numbers is not None else list(range(1, d.episode_count+1))
        target = target or int(d.entry.get("episode") or self.state.get("progress", 0)+1)
        d.ranges.blockSignals(True); d.ranges.clear()
        for offset in range(0, len(numbers), 12):
            chunk = numbers[offset:offset+12]
            d.ranges.addItem(f"{chunk[0]}–{chunk[-1]}", chunk[0])
            if target in chunk: d.ranges.setCurrentIndex(d.ranges.count()-1)
        d.ranges.blockSignals(False); d.ranges.setVisible(len(numbers) > 12)
        d.render_episodes()
        self.refresh_artwork()
        if hasattr(d, "reflow"): d.reflow()

    def episode_metadata(self, number):
        matches = [e for a in self.rows for e in a["episodes"] if e["anilist_episode"] == number]
        if len(matches) != 1:
            return {}
        ep = matches[0]
        return {"episode_title": ep["title"], "episode_art": ep["thumbnail"],
                "episode_description": ep["description"], "episode_air_date": ep["air_date"]}

    def refresh_artwork(self):
        self.art.hide(); self.description.hide(); self.description.clear()
        self.art.url = ""; self.art.setToolTip("")
        self.previous.setEnabled(False); self.next.setEnabled(False)
        arc = next((a for a in self.rows if a["id"] == self.selected_id), None)
        if not arc or self.mode.currentIndex() == 0:
            return
        ids = [a["id"] for a in self.rows]; index = ids.index(arc["id"])
        self.previous.setEnabled(index > 0); self.next.setEnabled(index+1 < len(ids))
        if not self.hidden("arc_art", arc) and arc["artwork"]["url"]:
            self.art.url = arc["artwork"]["url"]
            self.art.setToolTip(arc["artwork"]["kind"]+" · TMDB · not dedicated arc artwork")
            self.art.show(); self.art.update()
        if arc["description"] and not self.hidden("arc_description", arc):
            self.description.setText(arc["description"]); self.description.show()
