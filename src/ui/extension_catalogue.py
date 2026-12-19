"""Paint only visible catalogue rows; artwork comes from local, verified packages."""
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPainterPath, QPixmap, QRegion
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHeaderView,
    QMenu,
    QStyle,
    QStyledItemDelegate,
    QTableView,
)

from .extension_health import guidance, health_state, stamp, timeline
from .sidebar import colors, font

ICONS = Path(__file__).resolve().parents[2] / "assets/integrations/icons"
LEGACY = {"official-gogoanime", "official-animetwist"}
ROOT = QModelIndex()
INSTALLED, UPDATES, HEALTH, DEVELOPER = range(4)
TABS = ("Installed", "Updates", "Health", "Developer")
PANEL_RADIUS = 18


def snapshot_only(row):
    return bool(row.get("development") and not row["is_installed"])


def kind(row):
    if row.get("development"):
        return "Development"
    if row.get("local"):
        return "Local"
    return "Official" if row.get("official") else "Community"


def status(row):
    if snapshot_only(row):
        return "Not installed"
    state = health_state(row)
    if state in ("Incompatible", "Blocked", "Malfunctioning"):
        return state
    if (row["installed"] or {}).get("pending"):
        return "Queued"
    if row["update_available"] or row.get("update_target"):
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


def prepare_popups(root):
    """Qt paints menu and combo backgrounds in separate native popup windows."""
    windows = [root] if isinstance(root, QMenu) else root.findChildren(QMenu)
    for combo in root.findChildren(QComboBox):
        view = combo.view()
        popup = view.window()
        if popup.windowType() == Qt.WindowType.Popup:
            # The native combo delegate paints a square selection, and its
            # container can retain the platform frame despite inherited QSS.
            view.setItemDelegate(QStyledItemDelegate(view))
            windows.append(popup)
    for popup in windows:
        popup.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        popup.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint)
        popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        popup.setObjectName("extensionPopup")
        if not isinstance(popup, QMenu):
            popup.setStyleSheet("QFrame#extensionPopup { background:transparent; border:none; }")


def workspace_styles(ink):
    c = {key: color.name() for key, color in ink.items()}
    return f"""
        QMenu#extensionPopup, QFrame#extensionPopup QAbstractItemView {{
            background:{c['surface']}; color:{c['text']}; padding:6px; outline:0;
            border:1px solid {c['edge']}; border-radius:14px;
            selection-background-color:{c['accent']}; selection-color:white; }}
        QMenu#extensionPopup::item, QFrame#extensionPopup QAbstractItemView::item {{
            padding:8px 14px; border:none; border-radius:9px; }}
        QFrame#extensionPopup QAbstractItemView::item {{ padding:4px 12px; }}
        QMenu#extensionPopup::item:selected, QFrame#extensionPopup QAbstractItemView::item:selected {{
            background:{c['accent']}; color:white; }}
        QMenu#extensionPopup::item:disabled {{ color:{c['muted']}; }}
        QMenu#extensionPopup::separator {{ height:1px; background:{c['edge']}; margin:5px 10px; }}
        QPlainTextEdit, QTextBrowser {{ background:{c['surface']}; color:{c['text']};
            border:1px solid {c['edge']}; padding:9px; border-radius:14px; }}
        QPlainTextEdit:focus, QTextBrowser:focus {{ border-color:{c['highlight']}; }}
        QScrollBar:vertical {{ background:transparent; border:none; width:10px; margin:10px 2px; }}
        QScrollBar::handle:vertical {{ background:{c['edge']}; border-radius:3px; min-height:32px; }}
        QScrollBar::handle:vertical:hover {{ background:{c['muted']}; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; border:none; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background:transparent; }}
    """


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
            if self.tab == HEALTH:
                return guidance(row, include_check=False)+"\n"+timeline(row)
            if snapshot_only(row):
                return f"{package['name']} · Not installed\nRemoving this snapshot keeps your original files."
            return f"{package['name']} · {kind(row)}\n{summary(row)}\n{row['health']}"
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            action = ("More actions" if self.tab in (INSTALLED, HEALTH) else
                      "Remove snapshot" if snapshot_only(row) else
                      "Open Studio" if self.tab == DEVELOPER and row.get("folder") else
                      "Review update" if self.tab == UPDATES and status(row) == "Outdated" else "View Details")
            state = health_state(row) if self.tab == HEALTH else status(row)
            if self.tab == HEALTH and role == Qt.ItemDataRole.AccessibleTextRole and index.column() == 0:
                return f"{package['name']} · {state}\n{timeline(row)}"
            return (package["name"], row.get("publisher", package["author"]), row["installed_version"],
                    state, kind(row), action)[index.column()]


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
        p.setClipRect(rect, Qt.ClipOperation.IntersectClip)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(rect, c["surface"])
        if option.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            fill = QColor(c["accent"])
            fill.setAlpha(50 if table.hasFocus() or option.state & QStyle.State_MouseOver else 26)
            # Paint a single inset highlight across the visible columns. Each
            # delegate clips its slice, including during pixel scrolling.
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawRoundedRect(QRectF(5, rect.y()+4, table.viewport().width()-10, rect.height()-8), 14, 14)
        inner = rect.adjusted(12, 0, -8, 0)
        size = 16 if page.owner.cfg.data.tv_mode else 14
        if col == 0:
            side = 36 if tab == INSTALLED else 42
            row["art"].paint(p, QRect(inner.x()+2, rect.center().y()-side//2, side, side))
            inner.adjust(side+15, 0, 0, 0)
            package = row["package"]
            if tab == HEALTH:
                secondary = guidance(row)
                if row.get("attempted"):
                    secondary = f"Attempt: {stamp(row['attempted'])}   ·   Success: {stamp(row.get('matched'))}"
                if row.get("error"):
                    secondary = row["error"]
            elif tab == INSTALLED:
                secondary = ", ".join(domains(package))
                if table.isColumnHidden(1):
                    secondary = f"{row.get('publisher', package['author'])}  ·  {row['installed_version']}  ·  {kind(row)}"
            elif tab == UPDATES:
                secondary = f"{row['installed_version']}  →  {package['version']}   ·   {row.get('changelog') or summary(row)}"
            else:
                secondary = f"{package['version']}   ·   {row.get('validation', 'Imported')}   ·   {'Folder' if row.get('folder') else 'Package snapshot'}"
            if table.isColumnHidden(3):
                secondary = (health_state(row) if tab == HEALTH else status(row)) + "  ·  " + secondary
            line(p, table, inner.adjusted(0, 0, 0, -21), text, c["text"], size+1, True)
            line(p, table, inner.adjusted(0, 22, 0, 0), " ".join(secondary.split()), c["muted"], size-1)
        elif col == 3 or col == 5 and tab not in (INSTALLED, HEALTH):
            tone = ("highlight" if col == 5 else "positive" if text in ("Enabled", "Healthy") else
                    "error" if text in ("Incompatible", "Blocked", "Malfunctioning") else
                    "warning" if text in ("Queued", "Outdated", "Conflict", "No match") else "muted")
            face = font(table, size-1, True)
            p.setFont(face)
            width = min(rect.width()-8, QFontMetrics(face).horizontalAdvance(text)+24)
            pill = QRect(0, 0, width, 34 if col == 5 else 26)
            pill.moveCenter(rect.center())
            bg = QColor(c[tone])
            bg.setAlpha(33 if col == 5 else 24)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(pill, pill.height()/2, pill.height()/2)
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
        self.setAccessibleName("Extensions")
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
        compact = tab in (INSTALLED, HEALTH)
        self.horizontalHeader().setVisible(tab == INSTALLED)
        self.verticalHeader().setDefaultSectionSize(76 if self.page.owner.cfg.data.tv_mode else 68)
        for col, (size, show) in enumerate((
                (155, tab == INSTALLED and w >= 810), (94, tab == INSTALLED and w >= 810),
                (154, w >= (450 if compact else 595)), (132, tab == INSTALLED and w >= 900),
                (54 if compact else 164 if tab == DEVELOPER else 144, True)), 1):
            self.setColumnHidden(col, not show)
            self.setColumnWidth(col, size)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # QSS border-radius only rounds the frame. Clip the viewport, the
        # optional header and the scrollbar together at the outer edge.
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), PANEL_RADIUS, PANEL_RADIUS)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))
        self.arrange()

    def activate(self, index):
        row = index.data(Qt.ItemDataRole.UserRole)
        if not row:
            return
        if index.column() == 5:
            if self.catalogue.tab in (INSTALLED, HEALTH):
                self.page.context(row, self.viewport().mapToGlobal(self.visualRect(index).center()))
                return
            if snapshot_only(row):
                self.page.run("uninstall", row)
                return
            if self.catalogue.tab == DEVELOPER and row.get("folder"):
                self.page.open_studio(row.get("folder"))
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
