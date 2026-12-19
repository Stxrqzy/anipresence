"""Keyboard-accessible settings with a fixed search and category bar."""
from PySide6.QtCore import Qt, QTimer, QSignalBlocker, QPoint, QEvent
from PySide6.QtGui import QShortcut, QKeySequence, QColor, QPainter
from PySide6.QtWidgets import (QFrame, QPushButton, QVBoxLayout, QHBoxLayout,
                               QLabel, QAbstractButton, QComboBox, QLineEdit,
                               QWidget, QSizePolicy)
from .cinema import PinnedPage
from .modern import navigation_icon


class MatchMarker(QWidget):
    """Paint over the matched row without taking focus from the search field."""
    def highlight(self, control):
        self.parentWidget().removeEventFilter(self)
        self.setParent(control)
        control.installEventFilter(self)
        self.setGeometry(control.rect())
        self.show()
        self.raise_()

    def eventFilter(self, control, event):
        if event.type() == QEvent.Resize:
            self.setGeometry(control.rect())
        return False

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        accent = QColor(self.window().cfg.data.accent)
        painter.setPen(Qt.NoPen)
        painter.setBrush(accent)
        painter.drawRoundedRect(1, 4, 3, self.height()-8, 1.5, 1.5)
        accent.setAlpha(32)
        painter.setBrush(accent)
        painter.drawRoundedRect(self.rect(), 8, 8)


class SettingsPage(PinnedPage):
    def __init__(self):
        super().__init__()
        self.sections = []
        self.matches = []
        self.before_filter = None
        self.bar = QWidget(self)
        self.layout().insertWidget(0, self.bar)
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(0, 0, 0, 10)
        row.setSpacing(10)
        title = QLabel("Settings")
        title.setObjectName("pageTitle")
        row.addWidget(title)
        self.search = QLineEdit()
        self.search.setObjectName("settingsSearch")
        self.search.setPlaceholderText("Search settings…    Ctrl+F")
        self.search.setAccessibleName("Search settings")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(90)
        self.search.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.search.addAction(navigation_icon(1, "#9395a5"), QLineEdit.LeadingPosition)
        row.addWidget(self.search, 1)
        self.category = QComboBox()
        self.category.addItem("All settings")
        self.category.setAccessibleName("Filter settings by category")
        row.addWidget(self.category)
        self.result = QPushButton()
        self.result.setObjectName("ghost")
        self.result.setAccessibleName("Next matching setting")
        self.result.setToolTip("Next match · Enter")
        self.result.hide()
        row.addWidget(self.result)
        self.result.clicked.connect(self.advance)
        self.search.returnPressed.connect(self.advance)
        self.search.textChanged.connect(self.filter)
        self.category.currentIndexChanged.connect(self.filter)
        shortcut = QShortcut(QKeySequence.Find, self)
        shortcut.activated.connect(self.focus_search)
        clear = QShortcut(QKeySequence(Qt.Key_Escape), self.search)
        clear.setContext(Qt.WidgetShortcut)
        clear.activated.connect(self.reset)
        self.jump = QTimer(self, singleShot=True, interval=0)
        self.jump.timeout.connect(self.reveal)
        self.destination = None
        self.marker = MatchMarker(self)
        self.marker.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.marker.hide()

    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def add_section(self, section, category):
        self.sections.append(section)
        section.category = category
        if self.category.findText(category) < 0:
            self.category.addItem(category)

    def reset(self):
        with QSignalBlocker(self.search), QSignalBlocker(self.category):
            self.search.clear()
            self.category.setCurrentIndex(0)
        self.filter()

    def open_control(self, section, control):
        self.reset()
        section.expand()
        # Let the scroll range settle after restoring collapsed or filtered sections.
        self.destination = control
        self.jump.start()

    def filter(self, *_):
        self.jump.stop()
        self.destination = None
        self.marker.hide()
        words = self.search.text().casefold().split()
        category = self.category.currentText() if self.category.currentIndex() else ""
        active = bool(words or category)
        if active and self.before_filter is None:
            self.before_filter = [section.toggle.isChecked() for section in self.sections]
        self.matches.clear()
        self.position = 0
        for section in self.sections:
            visible = not category or category == section.category
            if words and visible:
                matches = section.find_matches(words)
                visible = bool(matches)
                self.matches.extend(matches)
            section.setVisible(visible)
            if visible and active:
                section.expand()
        if not active and self.before_filter is not None:
            for section, expanded in zip(self.sections, self.before_filter):
                section.toggle.setChecked(expanded)
            self.before_filter = None
        self.empty.setVisible(bool(words) and not self.matches)
        self.result.setVisible(bool(self.matches))
        self.verticalScrollBar().setValue(0)
        if self.matches:
            self.jump.start()

    def advance(self):
        if self.matches:
            self.position = (self.position + 1) % len(self.matches)
            self.reveal()

    def reveal(self):
        if self.destination is not None:
            control, self.destination = self.destination, None
            y = control.mapTo(self.widget(), QPoint()).y()
            self.verticalScrollBar().setValue(y-20)
            return
        if not self.matches:
            return
        section, control = self.matches[self.position]
        section.expand()
        self.result.setText(f"{self.position + 1}/{len(self.matches)}  ›")
        self.result.setAccessibleName(f"Match {self.position + 1} of {len(self.matches)} · Next setting")
        self.widget().layout().activate()
        if not control.isVisibleTo(self.widget()):
            control = section.toggle
        self.marker.highlight(control)
        self.scroll.ensureWidgetVisible(control, 0, 64)


class SettingsSection(QFrame):
    def __init__(self, title, content, expanded=False):
        super().__init__()
        self.setObjectName("settingsSection")
        layout = QVBoxLayout(self); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(4)
        self.toggle = QPushButton(title.replace("&", "&&"))
        self.toggle.setObjectName("settingsToggle"); self.toggle.setCheckable(True); self.toggle.setChecked(expanded)
        self.toggle.setAccessibleName(title)
        self.update_icon(expanded)
        layout.addWidget(self.toggle); layout.addWidget(content)
        self.content = content
        content.setVisible(expanded)
        self.toggle.toggled.connect(content.setVisible)
        self.toggle.toggled.connect(self.update_icon)

    def update_icon(self, expanded):
        self.toggle.setIcon(navigation_icon(17 if expanded else 18, "#9291a6"))

    def expand(self):
        self.toggle.setChecked(True)

    def find_matches(self, words):
        # Index labels, option names and placeholders. Never read text inputs.
        title = self.toggle.accessibleName().casefold()
        hits = []
        combined = [title]
        for widget in self.content.findChildren(QWidget):
            if not widget.isVisibleTo(self.content) or widget.isWindow():
                continue
            if isinstance(widget, (QLabel, QAbstractButton)):
                values = [widget.text()]
            elif isinstance(widget, QLineEdit):
                values = [widget.placeholderText()]
            elif isinstance(widget, QComboBox) and not widget.isEditable():
                values = [widget.itemText(i) for i in range(widget.count())]
            else:
                continue
            values.extend((widget.toolTip(), widget.accessibleName()))
            info = " ".join(values).casefold()
            combined.append(info)
            if all(word in info for word in words):
                hits.append((self, widget))
        if all(word in title for word in words) and not hits:
            return [(self, self.toggle)]
        if not hits:
            section_text = " ".join(combined)
            if all(word in section_text for word in words):
                hits.append((self, self.toggle))
        return hits
