"""Theme resolution: map a stored theme name to an actual dark/light value.

Supports a ``system`` theme that follows Windows' light/dark app setting
(read from the registry), so the UI switches automatically at runtime.
"""
import sys


def _system_theme_is_dark():
    """True when Windows is in dark mode (or a non-Windows fallback)."""
    if not sys.platform.startswith("win"):
        return True
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return value == 0
    except (OSError, TypeError, ValueError):
        return True


def resolve_theme(theme, day_start=420, night_start=1140, *, now=None):
    """Return 'dark' or 'light' for a stored theme ('' is treated as dark)."""
    if theme == "system":
        return "dark" if _system_theme_is_dark() else "light"
    if theme == "scheduled":
        from datetime import datetime
        now = now or datetime.now()
        minute = now.hour * 60 + now.minute
        return "light" if (minute-day_start) % 1440 < (night_start-day_start) % 1440 else "dark"
    return theme if theme in ("light", "oled") else "dark"


def interface_theme(config):
    return resolve_theme(config.theme, config.day_start, config.night_start)
