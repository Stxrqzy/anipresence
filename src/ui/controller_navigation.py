"""Opt-in Windows XInput navigation through ordinary Qt keyboard events."""
import ctypes
import sys
import time

from PySide6.QtCore import QObject, QTimer, QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QAbstractButton


class _Gamepad(ctypes.Structure):
    _fields_ = [("buttons", ctypes.c_ushort), ("left_trigger", ctypes.c_ubyte),
                ("right_trigger", ctypes.c_ubyte), ("left_x", ctypes.c_short),
                ("left_y", ctypes.c_short), ("right_x", ctypes.c_short), ("right_y", ctypes.c_short)]


class _State(ctypes.Structure):
    _fields_ = [("packet", ctypes.c_uint32), ("gamepad", _Gamepad)]


def direction_buttons(buttons, x, y):
    """Use a conservative stick dead zone; a dominant axis avoids diagonal chatter."""
    if abs(x) > 16000 and abs(x) > abs(y):
        buttons |= 0x0008 if x > 0 else 0x0004
    elif abs(y) > 16000:
        buttons |= 0x0001 if y > 0 else 0x0002
    return buttons


class ButtonRepeater:
    def __init__(self):
        self.previous = 0; self.deadlines = {}

    def sample(self, buttons, now):
        result = []
        for bit in (1, 2, 4, 8, 0x100, 0x200, 0x1000, 0x2000):
            if buttons & bit:
                fresh = not self.previous & bit
                # Only directional/focus movements repeat, never accept/cancel.
                if fresh or (bit < 0x1000 and now >= self.deadlines.get(bit, float("inf"))):
                    result.append(bit)
                    self.deadlines[bit] = now + (.45 if fresh else .12)
            else:
                self.deadlines.pop(bit, None)
        self.previous = buttons
        return result


class ControllerNavigation(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner; self.reader = None; self.repeater = ButtonRepeater(); self.await_release = True
        self.status = "XInput navigation is available on Windows."
        if sys.platform == "win32":
            for name in ("xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll"):
                try:
                    dll = ctypes.WinDLL(name)
                    self.reader = dll.XInputGetState
                    self.reader.argtypes = [ctypes.c_uint32, ctypes.POINTER(_State)]
                    self.reader.restype = ctypes.c_uint32
                    self.status = "Waiting for an XInput controller."
                    break
                except (OSError, AttributeError):
                    continue
        self.timer = QTimer(self); self.timer.setInterval(80); self.timer.timeout.connect(self.poll)

    def configure(self):
        if self.owner.cfg.data.tv_mode and self.owner.cfg.data.controller_navigation and self.reader:
            self.timer.start()
        else:
            self.timer.stop(); self.repeater = ButtonRepeater(); self.await_release = True

    def poll(self):
        active = QApplication.activeWindow()
        if not active or not (active is self.owner or self.owner.isAncestorOf(active)):
            self.repeater = ButtonRepeater(); self.await_release = True
            return
        for index in range(4):
            state = _State()
            if self.reader(index, ctypes.byref(state)) == 0:
                self.status = f"Controller {index+1} connected · D-pad/stick, A/B, shoulder focus."
                pad = state.gamepad
                buttons = direction_buttons(pad.buttons, pad.left_x, pad.left_y)
                if self.await_release:
                    if not buttons:
                        self.await_release = False
                    return
                for button in self.repeater.sample(buttons, time.monotonic()):
                    self.send(button, active)
                return
        self.status = "No XInput controller connected."
        self.repeater = ButtonRepeater(); self.await_release = True

    def send(self, button, active):
        key = {1: Qt.Key_Up, 2: Qt.Key_Down, 4: Qt.Key_Left, 8: Qt.Key_Right,
               0x100: Qt.Key_Backtab, 0x200: Qt.Key_Tab, 0x1000: Qt.Key_Return, 0x2000: Qt.Key_Escape}[button]
        target = QApplication.focusWidget() or active
        if button == 0x1000 and isinstance(target, QAbstractButton):
            target.click(); return
        modifiers = Qt.ShiftModifier if button == 0x100 else Qt.NoModifier
        QApplication.sendEvent(target, QKeyEvent(QEvent.KeyPress, key, modifiers))
        QApplication.sendEvent(target, QKeyEvent(QEvent.KeyRelease, key, modifiers))
