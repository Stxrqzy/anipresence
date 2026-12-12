"""Paint only visible catalogue rows; artwork comes from local, verified packages."""
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QTableView,
)

from .sidebar import colors, font

ICONS = Path(__file__).resolve().parents[2] / "assets/integrations/icons"
LEGACY = {"official-gogoanime", "official-animetwist"}
ROOT = QModelIndex()


def kind(row):
    if row.get("development"):
        return "Development"
    return "Official" if row.get("official") else "Community"


def status(row):
    health = row["health"]
    if row.get("unavailable") or health.startswith("Blocked"):
        if "incompatible" in health or "browser extension" in health:
            return "Incompatible"
        return "Blocked"
    if health.startswith("Needs attention"):
        return "Malfunctioning"
    if (row["installed"] or {}).get("pending"):
        return "Queued"
    if row["update_available"]:
        return "Outdated"
    if not row["is_installed"]:
        return "Available"
    return "Enabled" if row["installed"].get("enabled") else "Disabled"


def summary(row):
    if row["package"]["id"] in LEGACY:
        return "Legacy adapter · service availability unverified"
    return row["package"]["description"].split(" Trusted built-in")[0]


def domains(package):
    """Readable search terms for native host families; SDK permissions stay exact."""
    if package["kind"] != "trusted-adapter":
        return package["hosts"]
    families = {
        "official-gogoanime": ["gogoanime*.*", "gogo-stream*.*", "gogoplay*.*"],
        "official-animepahe": ["animepahe."+tld for tld in ("ru", "su", "pw", "com", "org")],
        "official-bilibili": ["bilibili.tv", "bilibili.com"],
        "official-wcofun": ["wco.*", "wcostream.*", "wcofun.*", "wcoflix.tv"],
    }
    return families.get(package["id"], [
        host.removeprefix(r"(?:^|\.)").strip("^$").replace(r"\.", ".").replace("[a-z]{2,24}", "*")
        for host in package["hosts"]
    ])


@lru_cache(maxsize=32)
def bundled_icon(identity):
    return QIcon(str(ICONS / (identity + ".svg")))


def artwork(row):
    package = row["package"]
    if row.get("official"):
        return bundled_icon(package["id"])
    pixmap = QPixmap()
    if row.get("icon") and pixmap.loadFromData(row["icon"]):
        return QIcon(pixmap)
    # Signed listing before download, or unreadable third-party PNG.
    pixmap = QPixmap(96, 96)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor.fromHsv(sum(map(ord, package["id"])) % 360, 140, 135))
    painter.drawRoundedRect(pixmap.rect(), 22, 22)
    face = painter.font()
    face.setPixelSize(46)
    face.setBold(True)
    painter.setFont(face)
    painter.setPen(Qt.GlobalColor.white)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, package["name"][:1].upper())
    painter.end()
    return QIcon(pixmap)


def line(painter, widget, rect, text, color, size=14, bold=False):
    face = font(widget, size, bold)
    painter.setPen(color)
    painter.setFont(face)
    painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                     QFontMetrics(face).elidedText(text, Qt.TextElideMode.ElideRight, max(0, rect.width())))


def palette(owner):
    values = colors(owner)
    light = owner._applied_theme == "light"
    if light:
        values["surface"] = QColor("#ffffff")
    elif owner._applied_theme == "oled":
        values["surface"] = QColor("#0c0c0c")
        values["edge"] = QColor("#282828")
    accent = values["accent"]
    values["highlight"] = accent.darker(165) if light else accent.lighter(140)
    values["positive"] = QColor("#087750" if light else "#55d9a0")
    values["warning"] = QColor("#985207" if light else "#ffc168")
    values["error"] = QColor("#ae233a" if light else "#ff929d")
    return values


class FeaturedCard(QPushButton):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.row = None
        self.setObjectName("featuredCard")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(126)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(lambda: page.open_details(self.row))

    def bind(self, row):
        self.row = row
        if row:
            self.setAccessibleName("View details: " + row["package"]["name"])
            self.setToolTip(summary(row))
        self.update()

    def paintEvent(self, event):
        if not self.row:
            return
        row = self.row
        c = self.page.ink
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        hot = self.underMouse() or self.hasFocus()
        p.setPen(QPen(c["highlight"] if hot else c["edge"], 1.5 if hot else 1))
        p.setBrush(c["surface"])
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 14, 14)
        w = self.width() - 32
        row["art"].paint(p, QRect(16, 15, 42, 42))
        line(p, self, QRect(70, 13, w-54, 23), row["package"]["name"], c["text"], 16, True)
        line(p, self, QRect(70, 36, w-54, 20), kind(row), c["muted"], 13)
        line(p, self, QRect(16, 63, w, 21), summary(row), c["muted"], 13)
        installed = row["is_installed"]
        label = "Installed" if installed else "Available"
        line(p, self, QRect(16, 90, w//2, 22), label, c["positive"] if installed else c["muted"], 13)
        line(p, self, QRect(w-74, 90, 94, 22), "View Details  ›", c["highlight"], 13, True)
        p.end()


class CatalogueModel(QAbstractTableModel):
    headers = ("Extension", "Publisher", "Version", "Status", "Type", "")

    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []
        self.tab = 0

    def replace(self, rows, tab):
        self.beginResetModel()
        self.tab, self.rows = tab, rows
        self.endResetModel()

    def rowCount(self, parent=ROOT):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=ROOT):
        return len(self.headers)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.headers[section]

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        row = self.rows[index.row()]
        package = row["package"]
        if role == Qt.ItemDataRole.UserRole:
            return row
        if role == Qt.ItemDataRole.ToolTipRole:
            return f"{package['name']} · {kind(row)}\n{summary(row)}\n{row['health']}"
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            action = ("More actions" if self.tab == 1 else "Open Studio" if self.tab == 3 and row.get("folder") else
                      "Update" if self.tab == 2 and status(row) == "Outdated" and not row.get("remote_only")
                      else "Install" if not row["is_installed"] and not row.get("unavailable") and not row.get("remote_only")
                      and not row.get("development")
                      else "View Details")
            return (package["name"], row.get("publisher", package["author"]), row["installed_version"],
                    status(row), kind(row), action)[index.column()]


class RowPainter(QStyledItemDelegate):
    def paint(self, p, option, index):
        table = self.parent()
        page = table.page
        c = page.ink
        row = index.data(Qt.ItemDataRole.UserRole)
        if not row:
            return
        text, col, tab = index.data(), index.column(), table.catalogue.tab
        rect = option.rect
        p.save()
        p.setClipRect(rect)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill = QColor(c["surface"])
        p.fillRect(rect, fill)
        if option.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            fill = QColor(c["accent"])
            fill.setAlpha(38 if table.hasFocus() or option.state & QStyle.State_MouseOver else 16)
            p.fillRect(rect, fill)
        p.setPen(c["edge"])
        p.drawLine(rect.bottomLeft(), rect.bottomRight())
        inner = rect.adjusted(12, 0, -8, 0)
        size = 16 if page.owner.cfg.data.tv_mode else 14
        if col == 0:
            side = 34 if tab == 1 else 42
            row["art"].paint(p, QRect(inner.x()+2, rect.center().y()-side//2, side, side))
            inner.adjust(side+15, 0, 0, 0)
            if tab == 1 and not table.isColumnHidden(1):
                line(p, table, inner, text, c["text"], size, True)
            else:
                package = row["package"]
                secondary = summary(row)
                if tab == 1:
                    secondary = f"{package['author']}  ·  {row['installed_version']}  ·  {kind(row)}"
                    if table.isColumnHidden(3):
                        secondary = status(row) + "  ·  " + secondary
                elif tab == 2:
                    secondary = f"{row['installed_version']}  →  {package['version']}   ·   {row.get('changelog') or secondary}"
                elif tab == 3:
                    secondary = f"{package['version']}   ·   {row.get('validation', 'Imported')}   ·   {row.get('folder') or 'Package snapshot'}"
                elif table.isColumnHidden(3):
                    secondary = ("Installed" if row["is_installed"] else kind(row)) + "  ·  " + secondary
                line(p, table, inner.adjusted(0, 0, 0, -21), text, c["text"], size+1, True)
                line(p, table, inner.adjusted(0, 22, 0, 0), " ".join(secondary.split()), c["muted"], size-1)
        elif col == 3 or col == 5 and tab != 1:
            if col == 3 and tab == 0 and text == "Enabled":
                text = "Installed"
            tone = ("highlight" if col == 5 else "positive" if text in ("Enabled", "Installed") else
                    "error" if text in ("Incompatible", "Blocked", "Malfunctioning") else
                    "warning" if text in ("Queued", "Outdated") else "muted")
            face = font(table, size-1, True)
            p.setFont(face)
            width = min(rect.width()-8, QFontMetrics(face).horizontalAdvance(text)+24)
            pill = QRect(0, 0, width, 34 if col == 5 else 26)
            pill.moveCenter(rect.center())
            bg = QColor(c[tone])
            bg.setAlpha(33 if col == 5 else 24)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(pill, 9 if col == 5 else 13, 9 if col == 5 else 13)
            p.setPen(c[tone])
            p.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)
        elif col == 5:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c["text"])
            for x in (-6, 0, 6):
                p.drawEllipse(rect.center() + QPoint(x, 0), 2, 2)
        else:
            line(p, table, inner, text, c["muted"], size)
        p.restore()


class CatalogueTable(QTableView):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.catalogue = CatalogueModel(self)
        self.setModel(self.catalogue)
        self.setItemDelegate(RowPainter(self))
        self.setWordWrap(False)
        self.setMouseTracking(True)
        self.setAccessibleName("Extensions catalogue")
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setShowGrid(False)
        self.verticalHeader().hide()
        self.horizontalHeader().setMinimumSectionSize(32)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.context)
        self.clicked.connect(self.activate)

    def arrange(self):
        tab = self.catalogue.tab
        w = self.width()
        self.horizontalHeader().setVisible(tab == 1)
        self.verticalHeader().setDefaultSectionSize(60 if tab == 1 and w >= 810 else 72)
        for col, (size, show) in enumerate((
                (155, tab == 1 and w >= 810), (94, tab == 1 and w >= 810),
                (144, w >= (450 if tab == 1 else 595)), (132, tab == 1 and w >= 900),
                (54 if tab == 1 else 138, True)), 1):
            self.setColumnHidden(col, not show)
            self.setColumnWidth(col, size)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def activate(self, index):
        row = index.data(Qt.ItemDataRole.UserRole)
        if not row:
            return
        if index.column() == 5:
            if self.catalogue.tab == 1:
                self.page.context(row, self.viewport().mapToGlobal(self.visualRect(index).center()))
                return
            if self.catalogue.tab == 3 and row.get("folder"):
                self.page.open_studio(row.get("folder"))
                return
            if index.data() in ("Update", "Install"):
                self.page.run("install", row)
                return
        self.page.open_details(row)

    def context(self, pos):
        index = self.indexAt(pos)
        if index.isValid():
            self.page.context(index.data(Qt.ItemDataRole.UserRole), self.viewport().mapToGlobal(pos))

    def keyPressEvent(self, event):
        index = self.currentIndex()
        if index.isValid():
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
                self.page.open_details(index.data(Qt.ItemDataRole.UserRole))
                return
            if event.key() == Qt.Key.Key_Menu or event.key() == Qt.Key.Key_F10 and event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.page.context(index.data(Qt.ItemDataRole.UserRole), self.viewport().mapToGlobal(self.visualRect(index).center()))
                return
        super().keyPressEvent(event)
