"""Presentation helpers for the desktop assistant, scoped to its page."""
from datetime import date, datetime

from PySide6.QtCore import QByteArray, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from .details import text
from .modern import navigation_icon
from .theme_art import page_title_style


_ICONS = {
    "plus": '<path d="M5 12h14M12 5v14"/>',
    "rail": '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M10 4v16"/>',
    "chat": '<path d="M21 11.6a8.8 8.8 0 0 1-12.8 8L3 21l1.4-5A8.9 8.9 0 1 1 21 11.6Z"/>',
    "more": '<path stroke-width="3.2" d="M4.5 12h.1m7.4 0h.1m7.4 0h.1"/>',
    "send": '<path d="M21.6 2.6 14.8 21l-3.9-8L3 9.5l18.6-6.9ZM11 13 21.6 2.6"/>',
    "stop": '<rect x="5" y="5" width="14" height="14" rx="2" fill="white"/>',
    "copy": '<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M5 16H4a1 1 0 0 1-1-1V5a2 2 0 0 1 2-2h10a1 1 0 0 1 1 1v1"/>',
    "details": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.5"/>',
    "sparkles": '<path d="M10 4Q11 11 18 12Q11 13 10 21Q9 13 2 12Q9 11 10 4Z" fill="currentColor"/>'
                '<path d="M19 2v6m-3-3h6m-2 11v4m-2-2h4"/>',
}


def icon(name, color):
    if isinstance(name, int):
        return navigation_icon(name, color)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" color="{color}" '
           f'fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" '
           f'stroke-linejoin="round">{_ICONS[name]}</svg>')
    image = QPixmap(64, 64)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    image.setDevicePixelRatio(2)
    return QIcon(image)


def button(caption, slot=None, *, glyph=None, hint=None, role="chatButton", size=32):
    control = QPushButton(caption)
    control.setObjectName(role)
    control.setCursor(Qt.PointingHandCursor)
    if slot:
        control.clicked.connect(slot)
    if hint:
        control.setToolTip(hint)
        control.setAccessibleName(hint)
    if glyph is not None:
        control.setProperty("glyph", glyph)
        control.setIconSize(QSize(20, 20) if size >= 36 else QSize(17, 17))
    if not caption:
        control.setFixedSize(size, size)
    return control


def apply_icons(parent, light):
    ink = "#675d79" if light else "#bbb6cf"
    violet = "#7441cf" if light else "#b38bff"
    icons = {}
    for control in parent.findChildren(QPushButton):
        glyph = control.property("glyph")
        if glyph is not None:
            color = "white" if control.objectName() == "chatPrimary" else violet if glyph == "sparkles" else ink
            if (glyph, color) not in icons:
                icons[glyph, color] = icon(glyph, color)
            control.setIcon(icons[glyph, color])


def divider():
    line = QFrame()
    line.setObjectName("chatDivider")
    line.setFixedHeight(1)
    return line


def day_title(day, *, group=False):
    age = (date.today() - day).days
    if age in (0, 1):
        return ("Today", "Yesterday")[age]
    if group:
        return "Last 7 days" if 2 <= age < 7 else "Older"
    return day.strftime("%b %d, %Y")


def paint_background(widget, theme):
    painter = QPainter(widget)
    light = theme == "light"
    if not getattr(widget, "_glass", False):
        painter.fillRect(widget.rect(), QColor("#f8f7fc" if light else "#000000" if theme == "oled" else "#0e0d16"))
    if theme == "oled":
        return
    painter.setRenderHint(QPainter.Antialiasing)
    w, h = widget.width(), widget.height()
    glow = QLinearGradient(0, h - 250, 0, h)
    glow.setColorAt(0, QColor(115, 61, 234, 0))
    glow.setColorAt(1, QColor(115, 61, 234, 16 if light else 30))
    painter.fillRect(widget.rect(), glow)
    painter.setPen(QPen(QColor(149, 99, 255, 27 if light else 38), .85))
    for i in range(14):
        path = QPainterPath()
        path.moveTo(0, h - 48 - 5*i)
        path.cubicTo(w*.32, h - 315 + i*12, w*.55, h + 175 - i*11, w, h - 182 + i*7)
        painter.drawPath(path)


class Bubble(QLabel):
    """Use the full line width for short questions and wrap to the available space."""
    def __init__(self, question):
        super().__init__(question)
        self.setObjectName("chatBubble")
        self.setTextFormat(Qt.PlainText)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.setWordWrap(True)
        self.setIndent(0)
        self.setAccessibleName("You: " + question)

    def sizeHint(self):
        hint = super().sizeHint()
        metrics = self.fontMetrics()
        width = max(metrics.horizontalAdvance(line) for line in self.text().split("\n"))
        hint.setWidth(width + self.contentsMargins().left() + self.contentsMargins().right() + 2)
        return hint


class ChatButton(QPushButton):
    """Keep the icon visible when an arbitrary question exceeds the rail width."""
    def __init__(self, title):
        super().__init__()
        self.title = title
        self.setObjectName("chatChoice")
        self.setProperty("glyph", "chat")
        self.setIconSize(QSize(16, 16))
        self.setAccessibleName(title)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        visible = self.fontMetrics().elidedText(self.title, Qt.ElideRight, max(0, self.width() - 36))
        self.setText(visible.replace("&", "&&"))
        self.setToolTip(self.title if visible != self.title else "")


class ChatRail(QFrame):
    selected = Signal(str)
    delete_requested = Signal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("chatRail")
        self.rows = []
        self.light = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 13, 12, 13)
        layout.setSpacing(10)
        heading = QHBoxLayout()
        heading.addWidget(text("Chats", "chatHeading"), 1)
        self.collapse = button("", glyph="rail", hint="Collapse chats", role="chatTool")
        heading.addWidget(self.collapse)
        layout.addLayout(heading)
        self.new = button("New Chat", glyph="plus", role="chatPrimary", size=38)
        layout.addWidget(self.new)
        self.search = QLineEdit()
        self.search.setAccessibleName("Search chats")
        self.search.setPlaceholderText("Search chats")
        self.search.setClearButtonEnabled(True)
        self.search_icon = self.search.addAction(QIcon(), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)
        self.list = QScrollArea()
        self.list.setAccessibleName("Conversation history")
        self.list.setWidgetResizable(True)
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        layout.addWidget(self.list, 1)
        layout.addWidget(divider())
        footer = QHBoxLayout()
        self.temporary = QCheckBox("Temporary chat")
        self.temporary.setToolTip("Start a fresh chat without reading or writing saved conversations.")
        footer.addWidget(self.temporary, 1)
        self.manage = button("", glyph="more", hint="Manage history", role="chatTool")
        menu = QMenu(self.manage)
        self.clear = menu.addAction("Clear all chats…", lambda: self.delete_requested.emit(""))
        self.manage.setMenu(menu)
        footer.addWidget(self.manage)
        layout.addLayout(footer)

    def populate(self, records, current):
        self.rows = []
        self.groups = {}
        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        active = None
        for chat in records:
            turns, identity = chat["turns"], chat["id"]
            group = day_title(datetime.fromtimestamp(turns[-1]["at"]).date(), group=True)
            if group not in self.groups:
                heading = text(group, "chatGroup")
                layout.addWidget(heading)
                self.groups[group] = heading
            row = QFrame()
            row.setObjectName("chatCurrent" if current == identity else "chatRow")
            actions = QHBoxLayout(row)
            actions.setContentsMargins(0, 0, 3, 0)
            actions.setSpacing(0)
            title = " ".join(turns[0]["question"].split())
            choice = ChatButton(title)
            choice.clicked.connect(lambda checked=False, key=identity: self.selected.emit(key))
            actions.addWidget(choice, 1)
            more = button("", glyph="more", hint="Manage chat", role="chatTool", size=28)
            more.setAccessibleName("Manage chat: " + title)
            menu = QMenu(more)
            menu.addAction("Delete chat…", lambda checked=False, key=identity: self.delete_requested.emit(key))
            more.setMenu(menu)
            actions.addWidget(more)
            layout.addWidget(row)
            if identity == current:
                active = row
            content = " ".join(value for turn in turns for value in (
                turn["question"], turn["text"], *(c["title"] for c in turn["cards"])))
            self.rows.append((row, group, " ".join(content.casefold().split())))
        self.empty = text("", "chatMeta")
        self.empty.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.empty)
        layout.addStretch()
        apply_icons(host, self.light)
        self._filter()
        self.list.setWidget(host)
        if active:
            self.list.ensureWidgetVisible(active)

    def _filter(self):
        query = " ".join(self.search.text().casefold().split())
        groups = set()
        for row, group, content in self.rows:
            matches = query in content
            row.setVisible(matches)
            if matches:
                groups.add(group)
        for group, heading in self.groups.items():
            heading.setVisible(group in groups)
        self.empty.setVisible(not groups)
        if self.temporary.isChecked():
            self.empty.setText("Temporary chats aren’t saved.")
        else:
            self.empty.setText("No matching chats" if query else "Your saved chats will appear here.")


def stylesheet(theme, glass=False):
    light = theme == "light"
    ink, muted, accent = ("#251e35", "#6c617f", "#6b38c7") if light else ("#f6f4ff", "#aaa5bf", "#ba9aff")
    panel, rail, edge = ("#ffffff", "#fefeff", "#ded9e9") if light else ("#1a1926", "#151420", "#302e40")
    if theme == "oled":
        panel, rail = "#0e0e14", "#08080d"
    if glass:
        from .frost import surface
        panel, rail = surface(panel, light), surface(rail, light)
    hover, selected = ("#f2edfa", "#ebe2ff") if light else ("#262337", "#352652")
    return f"""
    QWidget {{ background: transparent; color: {ink}; font-size: 14px; }}
    QLabel {{ border: none; padding: 0; }}
    QFrame#chatRail {{ background: {rail}; border: 1px solid {edge}; border-radius: 18px; }}
    QFrame#chatReply, QLabel#chatLogo {{ background: {panel}; border: 1px solid {edge}; border-radius: 15px; }}
    QLabel#chatLogo {{ border-radius: 12px; }}
    QLabel#chatBubble, QPushButton#chatPrimary {{
        color: white; background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #8954ef,stop:1 #6935cc);
        border-radius: 11px;
    }}
    QLabel#chatBubble {{ padding: 11px 15px; border-radius: 15px; border-top-right-radius: 5px; }}
    QFrame#chatComposer {{ background: {panel}; border: 1px solid {'#b8a6d8' if light else '#50416d'}; border-radius: 18px; }}
    QFrame#chatDivider {{ background: {edge}; border: none; }}
    QLabel#pageTitle {{{page_title_style(theme)}}}
    QLabel#chatHeading {{ font-weight: 700; font-size: 19px; padding-left: 4px; }}
    QLabel#chatName {{ font-weight: 650; font-size: 15px; }}
    QLabel#chatMeta, QLabel#chatGroup, QLabel#chatSubtitle {{ color: {muted}; font-size: 13px; }}
    QLabel#chatGroup {{ padding: 12px 6px 5px; font-weight: 600; }}
    QLabel#chatStamp {{ color: {muted}; font-size: 12px; }}
    QLabel#chatNotice {{ color: {accent}; font-size: 13px; }}
    QScrollArea, QPlainTextEdit {{ border: none; padding: 0; background: transparent; }}
    QPlainTextEdit {{ selection-background-color: #7043c9; selection-color: white; }}
    QLineEdit, QPushButton, QComboBox {{
        background: {panel}; color: {ink}; border: 1px solid {edge}; padding: 7px 10px;
        min-height: 18px; border-radius: 10px; font-size: 13px;
    }}
    QComboBox {{ padding-right: 27px; }}
    QComboBox QAbstractItemView, QMenu {{ background: {panel}; color: {ink}; }}
    QPushButton {{ font-weight: 600; }}
    QFrame#chatRow, QFrame#chatCurrent {{ border-radius: 9px; }}
    QFrame#chatRow:hover {{ background: {hover}; }}
    QFrame#chatCurrent {{ background: {selected}; }}
    QPushButton#chatChoice, QPushButton#chatTool {{
        background: transparent; border: 1px solid transparent; padding: 0; min-height: 26px; font-weight: 500;
    }}
    QPushButton#chatChoice {{ text-align: left; padding-left: 7px; min-height: 36px; }}
    QPushButton#chatTool:hover, QPushButton:hover, QComboBox:hover {{ background: {hover}; }}
    QPushButton#chatPrimary {{ border: 1px solid transparent; padding: 0; min-height: 38px; font-size: 14px; }}
    QPushButton#chatPrimary:hover {{ background: #8c57ee; }}
    QPushButton#chatPrimary:disabled {{ background: #7144c3; }}
    QPushButton:focus, QLineEdit:focus, QComboBox:focus {{ border-color: {accent}; }}
    QPushButton:disabled, QCheckBox, QComboBox:disabled {{ color: {muted}; font-size: 13px; }}
    QPushButton::menu-indicator {{ image: none; width: 0; }}
    QScrollBar:vertical {{ background: transparent; width: 6px; margin: 0; }}
    QScrollBar::handle:vertical {{ background: {'#cec6dc' if light else '#48425c'}; min-height: 25px; border-radius: 3px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    """
