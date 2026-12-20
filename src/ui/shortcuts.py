"""Window-scoped commands. Global hotkeys remain registered separately by Windows."""
from PySide6.QtGui import QKeySequence, QShortcut

from ..core.hotkeys import format_hotkey, parse_hotkey


COMMANDS = {
    "search": ("Search everywhere", "Ctrl+K", "_open_quick_search"),
    "sidebar": ("Toggle sidebar", "Ctrl+B", "_toggle_sidebar"),
    "overview": ("Overview", "Ctrl+1", 0),
    "browse": ("Browse", "Ctrl+2", 1),
    "history": ("History", "Ctrl+3", 2),
    "library": ("Library", "Ctrl+4", 3),
    "statistics": ("Statistics", "Ctrl+5", 4),
    "settings": ("Settings", "Ctrl+6", 5),
    "mini": ("Floating mini-player", "Ctrl+M", "_open_mini_companion"),
    "inbox": ("Notifications", "Ctrl+J", "_open_notifications"),
    "presence": ("Discord presence editor", "Ctrl+Shift+D", "_open_presence_designer"),
}
RESERVED = {"Ctrl+F", "Ctrl+A", "Ctrl+C", "Ctrl+V", "Ctrl+X", "Ctrl+Z", "Ctrl+Y",
            "Ctrl+Shift+Z", "Ctrl+Tab", "Alt+F4", "Alt+Tab"}


def key_sequence(spec):
    return QKeySequence(spec.replace("Win+", "Meta+"))


def bindings(config, global_fields):
    saved = config.shortcuts if isinstance(config.shortcuts, dict) else {}
    taken = {parse_hotkey(getattr(config, field, "")) for field in global_fields}
    result = {}
    for key, (_, default, _) in COMMANDS.items():
        parsed = parse_hotkey(saved.get(key))
        spec = format_hotkey(*parsed) if parsed else default
        if spec in RESERVED or spec.startswith("Shift+") or parse_hotkey(spec) in taken:
            spec = default
        if parse_hotkey(spec) in taken:
            spec = ""
        result[key] = spec
        taken.add(parse_hotkey(spec))
    return result


def install(owner):
    owner._shortcuts = {}
    for name, (_, _, action) in COMMANDS.items():
        shortcut = QShortcut(owner)
        shortcut.setAutoRepeat(False)
        if isinstance(action, int):
            shortcut.activated.connect(lambda page=action: owner._navigate(page))
        else:
            shortcut.activated.connect(getattr(owner, action))
        owner._shortcuts[name] = shortcut
    sync(owner)


def sync(owner):
    for name, spec in owner._shortcut_specs.items():
        owner._shortcuts[name].setKey(key_sequence(spec))
        owner._shortcut_buttons[name].set_spec(spec)
    owner._update_header_for_width()
    owner._sync_sidebar()


def conflict(owner, name, spec):
    if spec in RESERVED or spec.startswith("Shift+"):
        return "That combination is reserved for editing or navigation."
    for key, value in owner._shortcut_specs.items():
        if name != key and value == spec:
            return f"Already used by {COMMANDS[key][0]}."
    for key, field in owner._HOTKEY_CONFIG.items():
        if name != key and parse_hotkey(getattr(owner.cfg.data, field)) == parse_hotkey(spec):
            return f"Already used by {owner._HOTKEY_LABELS[key]}."
    return ""
