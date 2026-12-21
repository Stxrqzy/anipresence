"""Scoped styling for the modern shell; the classic theme remains independent."""
from .theme_art import surface_color


def navigation_icon(index, color):
    """Small vector icons, independent of installed symbol fonts."""
    from PySide6.QtCore import QByteArray, Qt
    from PySide6.QtGui import QIcon, QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer
    paths = [
        '<path d="M3 10 12 3l9 7v11h-6v-7H9v7H3z"/>',
        '<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/>',
        '<path d="M3 4v6h6M3 10a9 9 0 1 1 0 5M12 7v5l3 2"/>',
        '<rect x="3" y="4" width="7" height="17" rx="1"/><path d="m14 4 5-1 4 17-5 1zM5 8h3M5 17h3"/>',
        '<path d="M4 20V12h4v8m2 0V7h4v13m2 0V3h4v17M2 21h20"/>',
        '<path d="M10.3 2h3.4l.6 2.4 1.5.6 2.1-1.2 2.3 2.3L19 8.2l.6 1.5 2.4.6v3.4l-2.4.6-.6 1.5 1.2 2.1-2.3 2.3-2.1-1.2-1.5.6-.6 2.4h-3.4l-.6-2.4-1.5-.6-2.1 1.2-2.3-2.3L5 15.8l-.6-1.5-2.4-.6v-3.4l2.4-.6.6-1.5-1.2-2.1 2.3-2.3L8.2 5l1.5-.6Z"/><circle cx="12" cy="12" r="3.5"/>',
        '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="m7 8 3 3-3 3m6 2h4"/>',
        '<path d="M12 5C8 2 4 3 2 4v16c3-2 7-2 10 0 3-2 7-2 10 0V4c-3-2-7-2-10 1v15"/>',
        '<rect x="3" y="3" width="18" height="18" rx="4"/><path d="M7 12h10M12 7v10"/>',
        '<path d="M9 5H4a1 1 0 0 0-1 1v4h2a3 3 0 1 1 0 6H3v5a1 1 0 0 0 1 1h5v-2a3 3 0 1 1 6 0v2h5a1 1 0 0 0 1-1v-5h-2a3 3 0 1 1 0-6h2V6a1 1 0 0 0-1-1h-5V4a3 3 0 1 0-6 0z"/>',
        '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
        '<path d="m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16"/>',
        '<path d="M3 11a9 9 0 0 1 15-6l3 3V3m0 5h-5m5 5a9 9 0 0 1-15 6l-3-3v5m0-5h5"/>',
        '<path d="m10 3 2.3 6.7L19 12l-6.7 2.3L10 21l-2.3-6.7L1 12l6.7-2.3zM19 2v6m-3-3h6m-2 11v5m-2.5-2.5h5"/>',
        '<path d="M5 17h14l-1.5-3V9a5.5 5.5 0 0 0-11 0v5zM10 20q2 2 4 0"/>',
        '<circle cx="12" cy="5" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="12" cy="19" r="1"/>',
        '<path d="M3 7h18M3 17h18"/><path d="M8 4v6M16 14v6" stroke-width="3"/>',
        '<path d="m5 9 7 7 7-7"/>',
        '<path d="m9 5 7 7-7 7"/>',
        '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12ZM3 3l18 18"/><circle cx="12" cy="12" r="3"/>',
        '<rect x="2" y="4" width="20" height="16" rx="3"/><rect x="11" y="11" width="8" height="6" rx="1"/>',
        '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16"/>',
        '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M3 10h18"/>',
    ]
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24"><g fill="none" stroke="{color}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{paths[index]}</g></svg>'
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def modern_qss(theme, accent):
    light = theme == "light"
    surface = "#ffffff" if light else "#191c26"
    border = "#dfe3ed" if light else "#2b3040"
    muted = "#657086" if light else "#a4aec3"
    text = "#202638" if light else "#f0f3fb"
    hover = "#edf0f8" if light else "#252b3b"
    return f"""
    QWidget#modernRoot {{ background: transparent; }}
    QWidget#modernRoot QWidget#surfaceContent, QWidget#modernRoot QLabel, QWidget#modernRoot QCheckBox {{ background: transparent; }}
    QWidget#modernRoot QLabel#cover {{ background: {hover}; }}
    QWidget#modernRoot QLabel#avatar {{ background: {hover}; }}
    QWidget#modernRoot QLabel#chipOk {{ background: rgba(74, 222, 128, 0.12); }}
    QWidget#modernRoot QLabel#chipBad {{ background: rgba(248, 113, 113, 0.12); }}
    QWidget#modernRoot QFrame#sidebar {{ background: {surface}; border: 1px solid {border}; border-radius: 14px; }}
    QWidget#modernRoot QPushButton#navButton {{ background: transparent; color: {muted}; border: 0; border-radius: 8px; text-align: left; padding: 12px; font-weight: 600; }}
    QWidget#modernRoot QPushButton#navButton:hover {{ background: {hover}; color: {text}; }}
    QWidget#modernRoot QPushButton#navButton:checked {{ background: {accent}; color: white; }}
    QWidget#modernRoot QLabel#pageTitle {{ font-size: 26px; font-weight: 700; color: {text}; }}
    QWidget#modernRoot QLabel#pageDescription {{ color: {muted}; font-size: 13px; }}
    QWidget#modernRoot QLabel#titleLabel {{ font-size: 25px; font-weight: 700; color: {text}; }}
    QWidget#modernRoot QLabel#sectionLabel {{ color: {muted}; font-size: 11px; font-weight: 600; letter-spacing: 1px; }}
    QWidget#modernRoot QFrame#card, QWidget#modernRoot QFrame#controls {{ background: {surface}; border: 1px solid {border}; border-radius: 14px; }}
    QWidget#modernRoot QPushButton#ghost {{ background: transparent; border: 1px solid {border}; border-radius: 8px; padding: 9px 12px; color: {text}; }}
    QWidget#modernRoot QPushButton#ghost:hover {{ background: {hover}; border-color: {accent}; }}
    QWidget#modernRoot QPushButton:disabled {{ color: {muted}; background: transparent; }}
    QWidget#modernRoot QPushButton#ghost:disabled {{ color: {muted}; background: transparent; }}
    QWidget#modernRoot QProgressBar {{ background: {hover}; border: 0; border-radius: 3px; min-height: 6px; max-height: 6px; }}
    QWidget#modernRoot QProgressBar::chunk {{ background: {accent}; border-radius: 3px; }}
    QWidget#modernRoot QLineEdit, QWidget#modernRoot QComboBox, QWidget#modernRoot QSpinBox {{ border: 1px solid {border}; border-radius: 8px; padding: 8px; }}
    """


def oled_qss():
    return """
    QWidget, QMainWindow, QWidget#modernRoot, QWidget#classicRoot { background-color: #000000; color: #f5f5f5; }
    QWidget#modernRoot QFrame#sidebar, QWidget#modernRoot QFrame#card,
    QWidget#modernRoot QFrame#controls, QWidget#modernRoot QFrame#preview,
    QWidget#classicRoot QFrame#card, QWidget#classicRoot QFrame#controls,
    QWidget#modernRoot QFrame#continueStrip { background: #000000; border: 1px solid #303036; }
    QWidget#modernRoot QWidget#surfaceContent, QWidget#modernRoot QLabel,
    QWidget#classicRoot QWidget#surfaceContent, QWidget#classicRoot QLabel { background: transparent; }
    QWidget#modernRoot QLineEdit, QWidget#modernRoot QComboBox, QWidget#modernRoot QSpinBox,
    QWidget#modernRoot QListWidget#animeList, QWidget#modernRoot QTableWidget,
    QWidget#classicRoot QListWidget#animeList { background: #080808; }
    QWidget#modernRoot QComboBox QAbstractItemView { background: #101010; color: #f5f5f5; }
    """


def revamp_qss(theme, accent, glass=True):
    """Reference-inspired panels with neutral dark surfaces and accent controls."""
    light = theme == "light"
    ink = "#282137" if light else "#f5f1ff"
    muted = "#776a90" if light else "#b5aacd"
    edge = "rgba(107,79,160,55)" if light else "rgba(171,135,232,65)"
    panel = ("rgba(255,255,255,205)" if light else "rgba(26,24,45,210)") if glass else ("#ffffff" if light else "#191728")
    from PySide6.QtGui import QColor
    color = QColor(accent)
    brighter = color.lighter(140).name()
    darker = color.darker(150).name()
    top_edge = f"border-top-color: {'#ffffff' if light else '#61517e'};" if glass else ""
    return f"""
    QWidget#modernRoot {{ color: {ink}; }}
    QWidget#modernRoot QFrame#sidebar {{ background: {'rgba(246,241,255,225)' if light else 'rgba(18,15,33,230)'}; border: 1px solid {edge}; border-radius: 16px; }}
    QWidget#modernRoot QFrame#card, QWidget#modernRoot QFrame#controls,
    QWidget#modernRoot QFrame#preview, QWidget#modernRoot QFrame#continueStrip {{ background: {panel}; border: 1px solid {edge}; {top_edge} border-radius: 14px; }}
    QWidget#modernRoot QLabel#pageTitle {{ color: {ink}; font-size: 34px; font-weight: 750; }}
    QWidget#modernRoot QLabel#pageDescription {{ color: {muted}; font-size: 14px; }}
    QWidget#modernRoot QLabel#cardHeading {{ color: {ink}; font-size: 17px; font-weight: 700; }}
    QWidget#modernRoot QLabel#metricValue {{ color: {ink}; font-size: 29px; font-weight: 750; }}
    QWidget#modernRoot QLabel#sectionLabel {{ color: {muted}; font-size: 12px; letter-spacing: 0.4px; }}
    QWidget#modernRoot QLabel#titleLabel {{ font-size: 30px; }}
    QWidget#modernRoot QLabel#captionLabel {{ color: {brighter}; font-size: 14px; }}
    QWidget#modernRoot QPushButton#navButton {{ padding: 14px 12px; font-size: 14px; border: 1px solid transparent; border-radius: 11px; }}
    QWidget#modernRoot QPushButton#navButton:checked {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {darker},stop:1 {accent}); border: 1px solid {brighter}; color: white; }}
    QWidget#modernRoot QPushButton#profileButton {{ background: {panel}; border: 1px solid {edge}; border-radius: 12px; padding: 14px 10px; text-align: left; color: {ink}; }}
    QWidget#modernRoot QPushButton#primaryAction {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {brighter},stop:1 {accent}); border: 1px solid {brighter}; padding: 10px 18px; border-radius: 10px; color: white; }}
    QWidget#modernRoot QPushButton#ghost {{ border: 1px solid {edge}; padding: 9px 13px; border-radius: 9px; }}
    QWidget#modernRoot QLabel#chipOk {{ border: 1px solid rgba(55,210,125,110); color: {'#167c42' if light else '#67ef94'}; padding: 6px 12px; }}
    QWidget#modernRoot QLabel#chipBad {{ border: 1px solid rgba(245,92,120,100); color: {'#ad304d' if light else '#ff8599'}; padding: 6px 12px; }}
    QWidget#modernRoot QPushButton#winMin, QWidget#modernRoot QPushButton#winMax, QWidget#modernRoot QPushButton#winClose {{ background: transparent; border: none; border-radius: 5px; color: {muted}; font-size: 16px; padding: 0; }}
    QWidget#modernRoot QPushButton#winClose:hover {{ background: #bb3255; color: white; }}
    QWidget#modernRoot QPushButton#winMin:hover, QWidget#modernRoot QPushButton#winMax:hover {{ background: {panel}; color: {ink}; }}
    QWidget#modernRoot QTabBar::tab {{ background: {panel}; border: 1px solid {edge}; border-radius: 10px; padding: 9px 16px; color: {muted}; }}
    QWidget#modernRoot QTabBar::tab:selected {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {accent},stop:1 {darker}); border-color: {brighter}; color: white; }}
    QWidget#modernRoot QLineEdit, QWidget#modernRoot QComboBox {{ background: {'rgba(255,255,255,185)' if light else 'rgba(13,12,25,170)'}; border: 1px solid {edge}; padding: 9px 12px; border-radius: 9px; color: {ink}; }}
    QWidget#modernRoot QListWidget#animeList {{ background: {'rgba(255,255,255,130)' if light else 'rgba(13,12,25,110)'}; border: 1px solid {edge}; padding: 6px; }}
    QWidget#modernRoot QListWidget#animeList::item:selected {{ background: {'#e1d4fa' if light else '#34264f'}; border: none; }}
    QWidget#modernRoot QTableWidget {{ background: {panel}; alternate-background-color: {'#f0eafa' if light else '#201b32'}; color: {ink}; border: none; outline: none; selection-background-color: {darker}; selection-color: white; }}
    QWidget#modernRoot QTableWidget::item {{ padding: 8px; border: none; }}
    QWidget#modernRoot QHeaderView::section {{ background: {'#ece5f7' if light else '#252039'}; color: {muted}; border: none; padding: 12px 8px; font-weight: 600; }}
    QWidget#modernRoot QProgressBar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {accent},stop:1 {brighter}); }}
    """


def neutral_surfaces(qss, theme, accent):
    """Remove legacy violet/blue-gray surface tokens, retaining control accents."""
    qss += f"""
    QLabel#detailSynopsis {{ color: {'#292929' if theme == 'light' else '#e0e0e0'}; font-size: 15px; }}
    QFrame#detailHero, QFrame#detailHero QLabel {{ background: transparent; }}
    """
    if theme == "light":
        return qss
    import re
    from PySide6.QtGui import QColor
    preserved = {QColor(accent).name(), QColor(accent).lighter(140).name(),
                 QColor(accent).darker(150).name(), "#7c5cff", "#8b6cff", "#6a4ce0"}
    def hex_color(match):
        value = match[0]
        c = QColor(value)
        r, g, b = c.red(), c.green(), c.blue()
        if value.lower() not in preserved and b >= r and b > g and max(r, g, b)-min(r, g, b) < 100:
            gray = round(r*.299+g*.587+b*.114)
            return f"#{gray:02x}{gray:02x}{gray:02x}"
        return value
    def rgba(match):
        r, g, b = map(int, match.group(1, 2, 3))
        if b >= r and b > g and max(r, g, b)-min(r, g, b) < 100:
            gray = round(r*.299+g*.587+b*.114)
            return f"rgba({gray},{gray},{gray},{match[4]})"
        return match[0]
    qss = re.sub(r"#[0-9a-fA-F]{6}\b", hex_color, qss)
    qss = re.sub(r"rgba\(\s*(\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\s*\)", rgba, qss)
    base = surface_color(theme, accent).name()
    if theme == "dark":
        panel = surface_color(theme, accent, 1).name()
        raised = surface_color(theme, accent, 2).name()
        qss += f"""
        QDialog, QToolTip {{ background: {base}; }}
        QWidget#modernRoot QTableWidget {{ background: {panel}; alternate-background-color: {raised}; }}
        QWidget#modernRoot QHeaderView::section, QWidget#modernRoot QTabBar::tab:!selected {{ background: {raised}; }}
        """
    qss += f"""
    QWidget#modernRoot, QWidget#classicRoot, QMainWindow {{ background: {base}; }}
    QMenu {{ background: {base}; color: #eeeeee; border: 1px solid #383838; padding: 6px; }}
    QMenu::item {{ padding: 10px 18px; }}
    QMenu::item:selected {{ background: {accent}; color: white; }}
    QFrame#detailHero, QFrame#detailHero QLabel {{ background: transparent; }}
    """
    return qss
