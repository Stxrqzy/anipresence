from types import SimpleNamespace
from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QWidget, QVBoxLayout, QScrollArea, QPushButton, QScroller
from src.ui.touch import TouchController


class Config:
    data = SimpleNamespace(touch_mode="automatic")
    def set(self, **values):
        for key, value in values.items(): setattr(self.data, key, value)


def test_native_touch_tap_drag_modality_and_restored_mouse(qt_application):
    window = QWidget(); window.cfg = Config()
    outer = QVBoxLayout(window); scroll = QScrollArea(); scroll.setWidgetResizable(True); outer.addWidget(scroll)
    host = QWidget(); layout = QVBoxLayout(host); scroll.setWidget(host)
    buttons = []
    calls = []
    for i in range(35):
        button = QPushButton(f"Title {i}"); button.setFixedHeight(32)
        button.clicked.connect(lambda checked=False, n=i: calls.append(n))
        layout.addWidget(button); buttons.append(button)
    window.resize(400, 450)
    touch = TouchController(window); window.show(); qt_application.processEvents()
    touch.configure("always"); qt_application.processEvents()
    assert buttons[0].height() >= 44
    assert QScroller.grabbedGesture(scroll.viewport()) != Qt.GestureType(0)
    device = QTest.createTouchDevice()
    viewport = scroll.viewport()
    point = buttons[0].mapTo(viewport, buttons[0].rect().center())
    QTest.touchEvent(viewport, device).press(0, point, viewport).commit()
    QTest.touchEvent(viewport, device).release(0, point, viewport).commit()
    QTest.qWait(400)
    assert calls == [0]
    calls.clear()
    point = QPoint(viewport.width()//2, viewport.height()-80)
    QTest.touchEvent(viewport, device).press(0, point, viewport).commit()
    for offset in (30, 60, 100, 150):
        QTest.touchEvent(viewport, device).move(0, point-QPoint(0, offset), viewport).commit()
        QTest.qWait(25)
    QTest.touchEvent(viewport, device).release(0, point-QPoint(0, 150), viewport).commit()
    QTest.qWait(400)
    assert scroll.verticalScrollBar().value() > 0
    assert not calls
    touch.configure("never"); qt_application.processEvents()
    assert buttons[0].minimumHeight() == 32 and buttons[0].maximumHeight() == 32
    scroll.verticalScrollBar().setValue(0); qt_application.processEvents()
    QTest.mouseClick(buttons[0], Qt.LeftButton)
    assert calls == [0]
    touch.configure("automatic"); touch.set_active(True)
    QTest.mouseClick(buttons[0], Qt.LeftButton)
    assert not touch.active and calls == [0, 0]
    window.close(); window.deleteLater()


def test_native_long_press_opens_context_without_click(qt_application):
    from PySide6.QtWidgets import QListWidget
    window = QWidget(); window.cfg = Config()
    outer = QVBoxLayout(window); items = QListWidget(); items.addItems(["One", "Two", "Three"]); outer.addWidget(items)
    items.setContextMenuPolicy(Qt.CustomContextMenu)
    menus, clicks = [], []
    items.customContextMenuRequested.connect(lambda point: menus.append(point))
    opened = QSignalSpy(items.customContextMenuRequested)
    items.itemClicked.connect(lambda item: clicks.append(item.text()))
    window.resize(400, 300); touch = TouchController(window); touch.configure("always")
    window.show(); qt_application.processEvents()
    viewport = items.viewport(); point = items.visualItemRect(items.item(0)).center()
    device = QTest.createTouchDevice()
    QTest.touchEvent(viewport, device).press(0, point, viewport).commit()
    if not opened.count():
        opened.wait(2500)
    QTest.touchEvent(viewport, device).release(0, point, viewport).commit()
    QTest.qWait(400)
    assert len(menus) == 1
    assert not clicks
    window.close(); window.deleteLater()
