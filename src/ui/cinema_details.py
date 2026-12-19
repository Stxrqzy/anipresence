"""Artwork-first anime details and paged episode browser."""
import math
import time
import webbrowser

from PySide6.QtCore import QPoint, QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidgetItem, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from ..anime.details import episode_schedule, known_episode_count
from ..core.airing import countdown
from ..core.media_identity import media_id
from .cinema import action, clear
from .details import DetailsPage, text
from .details_episodes import EpisodeCard, broadcast, local_time
from .details_widgets import Chips, Scene, icon, icon_button
from .library import PosterGrid, SECTIONS, STATUSES
from .playback import episode_number, resume_entry


class CinemaDetails(DetailsPage):
    def __init__(self):
        super().__init__()
        self.resume = {}
        self.schedule = {}
        self.episode_count = 0
        self.content_width = 740
        self.facts_expanded = False
        self.cast_panel = None
        self.hero = Scene()
        self.setWidget(self.hero)
        self.body = QVBoxLayout(self.hero)
        self.body.setSpacing(20)
        top = QHBoxLayout()
        top.addWidget(icon_button(action("", self.go_back), "back", "Back", 36))
        top.addWidget(self.notice, 1)
        top.addWidget(self.retry)
        self.trailer = action("Trailer", self.open_trailer)
        self.trailer.setStyleSheet("background:rgba(25,26,34,180);color:white;border-radius:17px;")
        top.addWidget(self.trailer)
        top.addWidget(icon_button(self.music, "music", "Music", 36))
        top.addWidget(icon_button(self.queue, "queue", "Smart Queue", 36))
        self.body.addLayout(top)

        self.split = QHBoxLayout()
        self.body.addLayout(self.split)
        self.body.addStretch()
        self.rail = QWidget()
        left = QVBoxLayout(self.rail)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(20)
        left.addWidget(self.poster)
        self.facts = QGridLayout()
        self.facts.setSpacing(11)
        self.facts.setColumnStretch(1, 1)
        left.addLayout(self.facts)
        left.addStretch()
        self.split.addWidget(self.rail)

        self.right = QWidget()
        self.right.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.split.addWidget(self.right, 1)
        body = QVBoxLayout(self.right)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(14)
        self.logo.setFixedHeight(116)
        self.logo.setMaximumWidth(480)
        self.title.setObjectName("cinemaHeroTitle")
        self.metadata = Chips()
        self.synopsis.setMaximumWidth(830)
        for widget in (self.logo, self.title, self.metadata, self.synopsis):
            body.addWidget(widget)
        body.addWidget(self.expand, 0, Qt.AlignLeft)
        self._build_actions(body)
        self.airing = text()
        body.addWidget(self.airing)
        self.info_toggle = action("Show anime information", self.toggle_facts, "ghost")
        body.addWidget(self.info_toggle)
        self.compact_facts = text("", "cinemaMuted")
        body.addWidget(self.compact_facts)

        self.tabs = {}
        tabs = QHBoxLayout()
        tabs.setSpacing(0)
        for index, caption in enumerate(("Episodes", "Cast && Crew", "Related", "More Like This")):
            button = action(caption, lambda checked=False, i=index: self.select_tab(i))
            button.setAccessibleName(caption.replace("&&", "&"))
            button.setCursor(Qt.PointingHandCursor)
            button.setCheckable(True)
            self.tabs[index] = button
            tabs.addWidget(button)
        tabs.addStretch()
        body.addLayout(tabs)
        self._build_episodes()
        self.cast = QWidget()
        self.cast_body = QVBoxLayout(self.cast)
        self.cast_body.setContentsMargins(0, 0, 0, 0)
        self.related_grid = PosterGrid()
        self.recommendation_grid = PosterGrid()
        self.pages = [self.episodes, self.cast, self.related_grid, self.recommendation_grid]
        for grid in self.pages[2:]:
            grid.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            grid.itemClicked.connect(lambda item: self.open(item.data(Qt.UserRole)))
            grid.itemActivated.connect(lambda item: self.open(item.data(Qt.UserRole)))
            grid.status_requested.connect(self.show_status_menu)
        for page in self.pages:
            body.addWidget(page)
        self.empty = text("", "cinemaMuted")
        body.addWidget(self.empty)
        body.addStretch()

        self.airing_timer = QTimer(self)
        self.airing_timer.timeout.connect(self.refresh_airing)
        self.visible_artwork_timer = QTimer(self)
        self.visible_artwork_timer.setSingleShot(True)
        self.visible_artwork_timer.setInterval(60)
        self.visible_artwork_timer.timeout.connect(self.refresh_artwork)
        self.verticalScrollBar().valueChanged.connect(lambda _: self.visible_artwork_timer.start())
        self.select_tab(0)

    def _build_actions(self, body):
        self.watch.setIcon(icon("play", "#111111"))
        self.watch.setIconSize(QSize(20, 20))
        self.watch.setCursor(Qt.PointingHandCursor)
        self.watch.setFixedHeight(46)
        self.watch.setStyleSheet("""
            QPushButton {background:white;color:#0c0d10;border:0;border-radius:23px;
                         font-size:15px;font-weight:700;padding:0 23px;min-height:46px;}
            QPushButton:hover, QPushButton:focus {background:#dedee4;}
            QPushButton:disabled {color:#60616b;background:#d3d3d8;}
        """)
        self.watch.clicked.connect(lambda: self.window()._watch_anime(self.resume))
        self.library_action = icon_button(action("", self.list_menu), "eye", "Update library")
        self.bell = icon_button(action("", self.reminders), "bell", "Airing reminders for your Watching list")
        self.share_action = icon_button(action("", self.share), "share", "Copy AniList link")
        self.anilist = action("AniList", self.open_anilist)
        self.mal = action("MAL", self.open_mal)
        for button, label in ((self.anilist, "AniList"), (self.mal, "MyAnimeList")):
            button.setToolTip(f"Open on {label}")
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet("QPushButton {color:white;background:rgba(35,36,44,190);border-radius:17px;"
                                 "font-size:13px;min-height:20px;padding:6px 12px;border:1px solid rgba(255,255,255,50);}"
                                 "QPushButton:hover,QPushButton:focus {border-color:white;}")
        self.buttons = [QHBoxLayout(), QHBoxLayout()]
        self.actions = [self.watch, self.library_action, self.bell, self.share_action, self.anilist, self.mal]
        for row in self.buttons:
            row.setSpacing(10)
            row.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            body.addLayout(row)
        for button in self.actions:
            self.buttons[0].addWidget(button)

    def _build_episodes(self):
        self.episodes = QWidget()
        body = QVBoxLayout(self.episodes)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(10)
        self.toolbar = QGridLayout()
        self.toolbar.setColumnStretch(0, 1)
        self.toolbar.setSpacing(8)
        self.search_episode = QLineEdit()
        self.search_episode.setClearButtonEnabled(True)
        self.search_episode.setPlaceholderText("Search episodes")
        self.search_episode.setToolTip("Jump to a number or search available episode titles")
        self.search_episode.addAction(icon("search", "#999aa4"), QLineEdit.LeadingPosition)
        self.search_episode.returnPressed.connect(self.jump_episode)
        self.search_episode.textChanged.connect(self.filter_episodes)
        self.sort = QComboBox()
        self.sort.setAccessibleName("Episode order")
        self.sort.addItems(["Oldest first", "Newest first"])
        self.sort.currentIndexChanged.connect(self.sort_episodes)
        self.ranges.setAccessibleName("Episode range")
        self.grid_button = icon_button(QPushButton(), "grid", "Grid view", 36)
        self.list_button = icon_button(QPushButton(), "list", "List view", 36)
        for button in (self.grid_button, self.list_button):
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, b=button: self.set_grid(b is self.grid_button))
        self.grid_button.setChecked(True)
        self.toolbar.addWidget(self.ranges, 0, 1)
        self.toolbar.addWidget(self.sort, 0, 2)
        self.toolbar.addWidget(self.grid_button, 0, 3)
        self.toolbar.addWidget(self.list_button, 0, 4)
        body.addLayout(self.toolbar)
        body.addWidget(self.arc_navigator)
        body.addWidget(self.edit_feedback)
        self.episodes_layout = QGridLayout()
        self.episodes_layout.setHorizontalSpacing(20)
        self.episodes_layout.setVerticalSpacing(4)
        self.episodes_layout.setAlignment(Qt.AlignTop)
        body.addLayout(self.episodes_layout)
        body.addWidget(self.episode_note)
        self._titles = {}
        self._matches = None
        self._light = None

    def open(self, entry, remember=True):
        if entry.get("media_type", "ANIME") != "ANIME":
            return
        self.select_tab(0)
        self._titles.clear()
        with QSignalBlocker(self.search_episode):
            self.search_episode.clear()
        with QSignalBlocker(self.sort):
            self.sort.setCurrentIndex(0)
        self.facts_expanded = False
        self._reset_cast()
        super().open(entry, remember)

    def _reset_cast(self):
        clear(self.cast_body)
        self.cast_panel = None

    def receive(self, generation, result):
        if generation == self.generation and not result.get("error"):
            self._reset_cast()
        super().receive(generation, result)

    def select_tab(self, index):
        self.active_tab = index
        for i, button in self.tabs.items():
            button.setChecked(i == index)
            self.pages[i].setVisible(i == index)
        if index == 1 and not self.cast_panel:
            from .cinema_cast import CastCrewPanel
            self.cast_panel = CastCrewPanel(self.window(), dict(self.entry))
            self.cast_body.addWidget(self.cast_panel)
        self.empty.setVisible(index >= 2 and not self.pages[index].count())
        self.empty.setText("No related anime." if index == 2 else "No recommendations available.")
        self.reflow()
        self.visible_artwork_timer.start()

    def refresh_artwork(self):
        super().refresh_artwork()
        for grid in self.pages[2:]:
            if grid.isVisible():
                grid.viewport().update()

    def render(self):
        entry = self.entry
        self.progress_state = self.episode_state()
        self.resume = resume_entry(entry, self.progress_state)
        self.schedule = episode_schedule(entry)
        self.episode_count = max(known_episode_count(entry), max(self.schedule, default=0))
        self.title.setText(entry.get("title") or "Unknown")
        self.logo.setAccessibleName(self.title.text())
        self.metadata.render(entry, self.content_width)
        self.render_facts()
        identity = media_id(entry)
        self.library_action.setEnabled(bool(identity) and identity not in self.window()._library_modern.pending_edits)
        _, status = self.library_entry(entry)
        label = dict(STATUSES).get(status, "Add to library")
        self.library_action.setToolTip(f"Library · {label}")
        self.library_action.setAccessibleName(self.library_action.toolTip())
        self.trailer.setVisible(bool(entry.get("trailer_url")))
        self.anilist.setVisible(bool(identity))
        self.mal.setVisible(bool(episode_number(entry.get("mal_id"))))
        self.share_action.setVisible(bool(identity))
        self.bell.setVisible(bool(self.schedule) or entry.get("media_status") in ("RELEASING", "NOT_YET_RELEASED"))
        self.refresh_airing()
        # ArcNavigator owns page boundaries for both grouped and ungrouped views.
        self.arc_navigator.refresh()
        for key, grid in (("related", self.related_grid), ("recommendations", self.recommendation_grid)):
            grid.clear()
            for row in entry.get(key) or []:
                item = QListWidgetItem()
                item.setData(Qt.UserRole, row)
                item.setToolTip(row["title"])
                grid.addItem(item)
        self.select_tab(self.active_tab)

    def render_facts(self):
        clear(self.facts)
        e = self.entry
        aired = e.get("start_date") or {}
        tags = [tag.get("name") if isinstance(tag, dict) else tag for tag in e.get("tags") or []]
        tags = [name for name in tags if isinstance(name, str) and name]
        count = e.get("episodes") or e.get("episodes_total")
        values = [
            ("tv", "Format", e.get("format")),
            ("episodes", "Episodes", f"{count} episode{'s' if count != 1 else ''}" if count else ""),
            ("clock", "Duration", f"{e['duration']} min" if e.get("duration") else ""),
            ("calendar", "Season", f"{str(e.get('season') or '').title()} {e.get('season_year') or ''}".strip()),
            ("calendar", "Aired", "-".join(str(aired[k]) for k in ("year", "month", "day") if aired.get(k))),
            ("studio", "Studio", ", ".join(e.get("studios") or [])),
            ("status", "Status", str(e.get("media_status") or "").replace("_", " ").title()),
            ("title", "Native title", e.get("native_title")),
            ("tags", "Tags", " · ".join(tags[:25])),
        ]
        lines = []
        for symbol, name, value in values:
            if not value:
                continue
            if name == "Native title" and not all(self.fontMetrics().inFontUcs4(ord(c)) for c in value):
                # Some Windows installations lack the optional East Asian fonts.
                value = e.get("romaji_title")
                if not value or value == e.get("title"):
                    continue
                name = "Romanized title"
            image = QLabel()
            image.setPixmap(icon(symbol, "#9294a0").pixmap(18, 18))
            image.setToolTip(name)
            full = f"{name}: {value}"
            label = text(" · ".join(tags[:4]) if name == "Tags" else value)
            label.setToolTip(full)
            label.setAccessibleName(full)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            label.setStyleSheet("font-size:14px;")
            self.facts.addWidget(image, len(lines), 0, Qt.AlignTop)
            self.facts.addWidget(label, len(lines), 1)
            lines.append(full)
        self.compact_facts.setText("\n".join(lines))

    def render_episodes(self):
        clear(self.episodes_layout)
        self.cards = []
        numbers = list(self.episode_numbers())
        if self.sort.currentIndex():
            numbers.reverse()
        for number in numbers:
            card = EpisodeCard(self, number)
            self.cards.append((number, card.art, card.title, card.description, card))
        self.layout_cards()
        self.episode_note.setText("No matches in available episode titles." if self._matches is not None
                                  else "Episode information is not available yet.")
        self.episode_note.setVisible(not numbers)
        self.refresh_artwork()
        self.visible_artwork_timer.start()

    def columns(self):
        return 2 if self.content_width >= 810 and self.grid_button.isChecked() else 1

    def set_grid(self, enabled):
        self.grid_button.setChecked(enabled)
        self.list_button.setChecked(not enabled)
        self.layout_cards()

    def layout_cards(self):
        cols = self.columns()
        for column in (0, 1):
            self.episodes_layout.setColumnStretch(column, int(column < cols))
        for index, (*_, card) in enumerate(self.cards):
            self.episodes_layout.addWidget(card, index // cols, index % cols)

    def sort_episodes(self):
        page = self.ranges.count() - 1 if self.sort.currentIndex() else 0
        with QSignalBlocker(self.ranges):
            self.ranges.setCurrentIndex(page)
        self.render_episodes()

    def episode_numbers(self):
        if self._matches is not None:
            offset = max(0, self.ranges.currentIndex()) * 12
            return self._matches[offset:offset + 12]
        return super().episode_numbers()

    def filter_episodes(self, value):
        if self._matches is None and (not value.strip() or value.strip().isdecimal()):
            return
        self.arc_navigator.repage()

    def matching_episodes(self, numbers):
        value = self.search_episode.text()
        query = value.strip().casefold()
        if not query or query.isdecimal():
            self._matches = None
            return numbers
        for number, _, _, _, card in self.cards:
            if card.raw:
                self._titles[number] = card.raw[0]
        for number, row in (self.entry.get("streaming_stills") or {}).items():
            if row.get("episode_title"):
                self._titles[number] = row["episode_title"]
        for arc in self.arc_navigator.rows:
            for ep in arc["episodes"]:
                if ep["title"]:
                    self._titles[ep["anilist_episode"]] = ep["title"]
        self._matches = [n for n in numbers if query in self._titles.get(n, "").casefold()]
        return self._matches

    def jump_episode(self):
        number = episode_number(self.search_episode.text().strip())
        if 1 <= number <= self.episode_count:
            if self._arc_numbers is not None:
                self.arc_navigator.mode.setCurrentIndex(0)
            with QSignalBlocker(self.search_episode):
                self.search_episode.clear()
            self.arc_navigator.repage(number)
            card = next((card for n, *_, card in self.cards if n == number), None)
            if card:
                self.ensureWidgetVisible(card)
                card.setFocus()

    def library_entry(self, entry):
        identity = media_id(entry)
        found = next((e for e in self.window()._library_modern.entries
                      if identity and media_id(e) == identity), None)
        if found:
            status = found.get("status") or next((s for s, section in SECTIONS.items()
                                                  if section == found.get("library_section")), "")
            return dict(found), status
        # A first-time add should persist catalogue fields, never playback URLs or nested results.
        fields = ("title", "title_english", "aliases", "cover", "cover_url", "banner_url", "episodes",
                  "duration", "genres", "media_status", "season_year", "format", "mean_score", "season")
        row = {key: entry[key] for key in fields if key in entry}
        row.update(anilist_id=identity, next_airing_at=entry.get("airing_at") or entry.get("next_airing_at"),
                   next_airing_episode=entry.get("next_episode") or entry.get("next_airing_episode"))
        return row, ""

    def list_menu(self):
        self.show_status_menu(self.entry, self.library_action.mapToGlobal(QPoint(0, self.library_action.height() + 6)))

    def show_status_menu(self, entry, position):
        if not media_id(entry):
            return
        row, _ = self.library_entry(entry)
        self.window()._library_modern.show_status_menu(row, position)

    def reminders(self):
        window = self.window()
        window._navigate(window._library_tab_index)
        window._show_next_airing()

    def share(self):
        identity = media_id(self.entry)
        if identity:
            QApplication.clipboard().setText(f"https://anilist.co/anime/{identity}")
            self.notice.setText("AniList link copied")

    def open_anilist(self):
        identity = media_id(self.entry)
        if identity:
            webbrowser.open(f"https://anilist.co/anime/{identity}")

    def open_mal(self):
        identity = episode_number(self.entry.get("mal_id"))
        if identity:
            webbrowser.open(f"https://myanimelist.net/anime/{identity}")

    def open_trailer(self):
        url = self.entry.get("trailer_url") or ""
        if url.startswith(("https://www.youtube.com/watch?v=", "https://www.dailymotion.com/video/")):
            webbrowser.open(url)

    def toggle_facts(self):
        self.facts_expanded = not self.facts_expanded
        self.reflow()

    def refresh_airing(self):
        now = time.time()
        upcoming = sorted((at, n) for n, at in self.schedule.items() if at > now)
        self.airing.setVisible(bool(upcoming))
        delay = 60
        if upcoming:
            stamp, number = upcoming[0]
            delay = min(60, stamp - now)
            self.airing.setText(f"Episode {number} · Airs {countdown(stamp, now).lower()} · {local_time(stamp)} local time")
        for *_, card in self.cards:
            if card.raw:
                card.refresh_time()
        target = episode_number(self.resume.get("episode"))
        future = target and broadcast(self.entry, self.schedule, target, now=now)[0]
        self.watch.setEnabled(not future)
        self.watch.setText("Unreleased" if future else "Watch again" if self.resume.get("resume_kind") == "caught_up"
                           else f"Continue · Ep {target}" if target and (target > 1 or self.entry.get("episode")
                                                                        or self.resume.get("current_time"))
                           else "Watch now")
        if self.isVisible():
            self.airing_timer.start(max(100, math.ceil(delay * 1000)))

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_airing()
        self.reflow()
        self.visible_artwork_timer.start()

    def hideEvent(self, event):
        self.airing_timer.stop()
        super().hideEvent(event)

    def reflow(self):
        if not hasattr(self, "pages"):
            return
        width = self.viewport().width()
        narrow = width < 736
        margin = 16 if narrow else min(44, width // 34)
        gap = width // 36
        poster = min(248, max(174, int(width * .19)))
        self.content_width = width - 2 * margin - (0 if narrow else gap + poster)
        self.body.setContentsMargins(margin, 18, margin, 26)
        self.split.setSpacing(gap)
        self.rail.setVisible(not narrow)
        self.rail.setFixedWidth(poster)
        self.poster.setFixedSize(poster, int(poster * 1.5))
        self.info_toggle.setVisible(narrow and bool(self.compact_facts.text()))
        self.info_toggle.setText("Hide anime information" if self.facts_expanded else "Show anime information")
        self.compact_facts.setVisible(narrow and self.facts_expanded)
        content = self.content_width
        light = getattr(self.window(), "_applied_theme", "") == "light"
        ink = "#171820" if light else "white"
        if light != self._light:
            self._light = light
            secondary = "#343443" if light else "#ebebef"
            self.notice.setStyleSheet(f"color:{ink};font-size:13px;")
            self.synopsis.setStyleSheet(f"color:{secondary};font-size:15px;")
            self.airing.setStyleSheet(f"color:{secondary};font-size:13px;")
            self.expand.setStyleSheet(f"QPushButton {{background:transparent;color:{ink};border:none;"
                                      "font-size:14px;padding:0;} QPushButton:hover {text-decoration:underline;}")
        title_style = f"font-weight:750;color:{ink};font-size:{max(28, min(46, content // 17))}px;"
        if self.title.styleSheet() != title_style:
            self.title.setStyleSheet(title_style)
        self.metadata.fit(content)
        self.render_synopsis()
        offset = line = 0
        for button in self.actions:
            if button.isHidden():
                continue
            size = max(button.minimumWidth(), button.sizeHint().width())
            if offset + size > content:
                line = 1
            self.buttons[line].addWidget(button)
            offset += size + 10
        pad = min(17, max(1, (content - 315) // 8))
        for button in self.tabs.values():
            style = f"""
                QPushButton {{background:transparent;color:{'#595a67' if light else '#aaaab4'};border:0;border-radius:0;
                             padding:10px {pad}px;font-size:{12 if content < 390 else 14}px;
                             border-bottom:2px solid rgba(135,135,145,50);}}
                QPushButton:checked, QPushButton:hover, QPushButton:focus {{
                    color:{ink};border-bottom:2px solid {ink};}}
            """
            if button.styleSheet() != style:
                button.setStyleSheet(style)
        compact = content < 540
        self.toolbar.addWidget(self.search_episode, 0, 0, 1, 5 if compact else 1)
        for i, widget in enumerate((self.ranges, self.sort, self.grid_button, self.list_button)):
            self.toolbar.addWidget(widget, int(compact), i + 1)
        self.layout_cards()
        if self.active_tab >= 2:
            grid = self.pages[self.active_tab]
            grid.reflow()
            columns = max(1, grid.viewport().width() // max(1, grid.gridSize().width()))
            grid.setFixedHeight(math.ceil(grid.count() / columns) * grid.gridSize().height() + 12)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reflow()
        if hasattr(self, "visible_artwork_timer"):
            self.visible_artwork_timer.start()
