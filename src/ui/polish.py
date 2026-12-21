"""Shared control geometry and the identical illustrated V2/V3 sidebar."""
from .modern import modern_qss, revamp_qss, neutral_surfaces
from .theme_art import effects


def sidebar_qss(theme,accent,glass):
    # Reuse the actual V2 rules, so future sidebar changes cannot drift by layout.
    import re
    source=modern_qss(theme,accent)+revamp_qss(theme,accent,glass)
    rules=[]
    for selector,body in re.findall(r"([^{}]+)\{([^{}]*)\}",source):
        if any(name in selector for name in ("#sidebar","#navButton","#profileButton")) and "," not in selector:
            rules.append(selector+"{"+body+"}")
    source=neutral_surfaces("\n".join(rules),theme,accent)
    # neutral_surfaces adds global declarations; only sidebar rules belong here.
    source="\n".join(selector+"{"+body+"}" for selector,body in re.findall(r"([^{}]+)\{([^{}]*)\}",source)
                     if any(name in selector for name in ("#sidebar","#navButton","#profileButton")))
    return source+source.replace("#modernRoot","#cinemaRoot")


def controls_qss(owner):
    """Browse's filter controls, shared by all pages and dialogs."""
    from pathlib import Path
    from .sidebar import colors
    from .frost import enabled, translucent
    c = colors(owner)
    cfg = owner.cfg.data
    light = owner._applied_theme == "light"
    arrow=(Path(__file__).resolve().parents[2]/"assets"/("chevron-light.svg" if light else "chevron-dark.svg")).as_posix()
    style = effects(cfg)
    panel = translucent(c["surface"], round(style["opacity"]*2.55)) if enabled(owner) else c["surface"].name()
    ink, muted, edge, accent = (c[k].name() for k in ("text", "muted", "edge", "accent"))
    radius = style["radius"]
    hover = translucent(c["muted"], 32)
    pressed = translucent(c["muted"], 58)
    height, size = (36, 18) if cfg.tv_mode else (22, 14)
    focus = "3px solid #e5ae44" if cfg.tv_mode else f"1px solid {accent}"
    rules=f"""
    ROOT QPushButton, ROOT QPushButton#ghost, ROOT QLineEdit, ROOT QComboBox, ROOT QTimeEdit, ROOT QSpinBox, ROOT QDoubleSpinBox {{
        background:{panel};color:{ink};border:1px solid {edge};border-radius:{radius}px;
        padding:8px 12px;min-height:{height}px;font-weight:600;font-size:{size}px;selection-background-color:{accent};}}
    ROOT QLineEdit {{font-weight:400;font-size:{size+1}px;}}
    ROOT QComboBox {{padding:8px 3px 8px 12px;combobox-popup:0;}}
    ROOT QComboBox::drop-down {{border:0;width:25px;background:transparent;}}
    ROOT QComboBox::down-arrow {{image:url("{arrow}");width:16px;height:16px;}}
    ROOT QComboBox QLineEdit, ROOT QAbstractSpinBox QLineEdit {{
        background:transparent; border:none; padding:0; min-height:0; color:{ink};}}
    ROOT QPushButton:checked, ROOT QPushButton#ghost:checked {{
        background:{hover};color:{ink};border:1px solid {muted};}}
    ROOT QPushButton:hover, ROOT QPushButton#ghost:hover,
    ROOT QComboBox:hover {{background:{panel};border-color:{accent};color:{ink};}}
    ROOT QPushButton:pressed, ROOT QPushButton#ghost:pressed {{background:{pressed};}}
    ROOT QPushButton:focus, ROOT QPushButton#ghost:focus, ROOT QLineEdit:focus, ROOT QComboBox:focus,
    ROOT QSpinBox:focus, ROOT QDoubleSpinBox:focus, ROOT QTimeEdit:focus {{border:{focus};}}
    ROOT QPushButton:disabled, ROOT QPushButton#ghost:disabled, ROOT QComboBox:disabled {{
        background:{panel};color:{muted};border-color:{edge};}}
    ROOT QSlider::groove:horizontal {{border:0;background:{edge};height:5px;border-radius:2px;}}
    ROOT QSlider::sub-page:horizontal {{background:{accent};border-radius:2px;}}
    ROOT QSlider::handle:horizontal {{background:{ink};border:1px solid {edge};width:13px;margin:-5px 0;border-radius:7px;}}
    ROOT QSlider::handle:horizontal:focus {{border:2px solid {accent};}}
    ROOT QProgressBar#episodePosition {{background:transparent;border:0;}}
    ROOT QPushButton#bannerControl {{background:{translucent(c['text'], 20)};color:{ink};border:1px solid {translucent(c['text'], 32)};min-height:38px;padding:0 12px;border-radius:19px;}}
    ROOT QPushButton#bannerPlay {{background:{ink};color:{c['background'].name()};border:0;min-height:40px;padding:0 18px;border-radius:20px;}}
    ROOT QPushButton#bannerPlay:hover, ROOT QPushButton#bannerPlay:focus {{background:{accent};color:white;}}
    ROOT QPushButton#bannerPlay:disabled, ROOT QPushButton#bannerControl:disabled {{color:{muted};background:{panel};}}
    ROOT QPushButton#bannerControl:hover, ROOT QPushButton#bannerControl:focus {{background:{translucent(c['text'], 42)};border-color:{accent};}}
    ROOT QPushButton#bannerControl[upNext="true"] {{background:{translucent(c['accent'], 50)};border-color:{accent};}}
    ROOT QLabel#episodeClock {{color:{ink};font-size:13px;font-weight:600;}}
    ROOT QPushButton#dialogDismiss {{font-size:24px;padding:0;min-height:34px;border-radius:{min(radius,17)}px;}}
    ROOT QComboBox QAbstractItemView, ROOT QMenu {{font-size:{size}px;font-weight:600;}}
    ROOT QComboBox QAbstractItemView {{background:{panel};color:{ink};border:1px solid {edge};border-radius:8px;padding:6px;outline:0;selection-background-color:{accent};selection-color:white;}}
    ROOT QComboBox QAbstractItemView::item {{min-height:30px;padding:4px 10px;border-radius:6px;}}
    ROOT QTableWidget#activityTable {{background:transparent;color:{ink};border:0;outline:0;selection-background-color:{hover};selection-color:{ink};}}
    ROOT QTableWidget#activityTable::item {{border:0;padding:8px;}}
    ROOT QTableWidget#activityTable::item:selected {{background:{hover};color:{ink};border-left:2px solid {accent};}}
    ROOT QTableWidget#activityTable QHeaderView::section {{background:transparent;color:{muted};border:0;border-bottom:1px solid {edge};padding:10px 8px;font-size:11px;}}
    ROOT QPushButton#winMin, ROOT QPushButton#winMax, ROOT QPushButton#winClose {{
        padding:0;min-height:0;min-width:0;border:0;border-radius:5px;background:transparent;}}
    ROOT QPushButton#winMin:hover, ROOT QPushButton#winMax:hover {{background:{hover};}}
    ROOT QPushButton#winClose:hover {{background:#b73550;color:white;}}
    """
    # One fallback covers tool windows and dialogs; the page root also overrides
    # the base canvas's transparent child-widget rule.
    return rules.replace("ROOT ", "") + rules.replace("ROOT", "QWidget#cinemaRoot")
