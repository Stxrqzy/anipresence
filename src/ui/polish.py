"""Shared control geometry and the identical illustrated V2/V3 sidebar."""
from .modern import modern_qss, revamp_qss, neutral_surfaces
from .theme_art import surface_color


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


def controls_qss(theme,accent):
    from pathlib import Path
    light=theme=="light"
    arrow=(Path(__file__).resolve().parents[2]/"assets"/("chevron-light.svg" if light else "chevron-dark.svg")).as_posix()
    if light:
        panel,hover,pressed,ink,muted,edge="#f4f4f6","#e9e9ee","#dedee6","#202027","#777780","#dcdce3"
    elif theme == "oled":
        panel,hover,pressed,ink,muted,edge="#202024","#2b2b31","#34343c","#eeeef2","#888891","#38383f"
    else:
        panel = surface_color(theme, accent, 2).name()
        hover,pressed,ink,muted,edge="#232329","#303037","#eeeef2","#9999a3","#393940"
    rules=f"""
    ROOT QPushButton {{background:{panel};color:{ink};border:1px solid {edge};border-radius:10px;padding:8px 12px;min-height:18px;font-weight:600;}}
    ROOT QPushButton:hover {{background:{hover};border-color:{muted};}}
    ROOT QPushButton:pressed {{background:{pressed};}}
    ROOT QPushButton:checked {{background:{accent};border-color:{accent};color:white;}}
    ROOT QPushButton:focus, ROOT QLineEdit:focus, ROOT QComboBox:focus, ROOT QSpinBox:focus {{border:1px solid {accent};}}
    ROOT QPushButton:disabled {{background:{panel};color:{muted};border-color:{edge};}}
    ROOT QPushButton#ghost {{background:transparent;color:{ink};border:1px solid {edge};border-radius:10px;padding:8px 12px;}}
    ROOT QPushButton#ghost:hover {{background:{hover};border-color:{accent};}}
    ROOT QPushButton#ghost:focus {{border-color:{accent};}}
    ROOT QPushButton#primaryAction, ROOT QPushButton#cinemaPrimary {{background:{accent};color:white;border:1px solid {accent};border-radius:11px;padding:10px 16px;}}
    ROOT QPushButton#primaryAction:hover, ROOT QPushButton#cinemaPrimary:hover {{background:{pressed};border-color:{accent};color:{ink};}}
    ROOT QPushButton#cinemaNav {{background:{panel};color:{muted};border:1px solid {edge};border-radius:10px;padding:8px 12px;}}
    ROOT QPushButton#cinemaNav:checked {{background:{accent};border-color:{accent};color:white;}}
    ROOT QPushButton#cinemaNav:focus {{border-color:{accent};}}
    ROOT QLineEdit, ROOT QComboBox, ROOT QComboBox#cinemaFilter, ROOT QSpinBox {{
        background:{panel};color:{ink};border:1px solid {edge};border-radius:10px;padding:8px 12px;min-height:18px;selection-background-color:{accent};}}
    ROOT QComboBox, ROOT QComboBox#cinemaFilter {{padding-right:12px;combobox-popup:0;}}
    ROOT QComboBox:hover, ROOT QComboBox#cinemaFilter:hover {{border-color:{muted};}}
    ROOT QComboBox#cinemaFilter:focus {{border-color:{accent};}}
    ROOT QComboBox::drop-down {{border:0;width:26px;background:transparent;}}
    ROOT QComboBox::down-arrow {{image:url("{arrow}");width:16px;height:16px;}}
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
    return "\n".join(rules.replace("ROOT",f"QWidget#{root}") for root in ("classicRoot","modernRoot","cinemaRoot","quickSearchDialog","themeEditor","workspaceDialog"))
