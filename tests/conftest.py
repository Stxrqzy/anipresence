"""Keep Qt's process-wide application alive across test modules."""
import os
import gc
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session", autouse=True)
def qt_application():
    # Module-local fixtures must reuse one application: recreating QApplication
    # in the same process leaves native chart/style resources with stale owners.
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


@pytest.fixture(autouse=True)
def qt_deferred_deletes(qt_application, monkeypatch):
    # Each test models a separate desktop process. A retained worker or Qt
    # callback from another profile must not silence this process's journal.
    import weakref
    from src import credentials
    from src.core import privacy
    monkeypatch.setattr(privacy, "_services", weakref.WeakValueDictionary())
    # Registered credentials persist for the process lifetime. Synthetic tokens
    # such as "other" must not redact unrelated later tests' activity messages.
    monkeypatch.setattr(credentials, "_known", set())
    # MainWindow applies its stylesheet to the shared QApplication. Restore
    # standalone widget metrics even in tests that build the window directly.
    previous_stylesheet = qt_application.styleSheet()
    enabled=gc.isenabled()
    gc.disable()
    yield
    # processEvents() alone does not drain deleteLater() without app.exec().
    # Dispose each test's windows/charts before the next global stylesheet change.
    from PySide6.QtCore import QCoreApplication, QEvent
    # Collect Python signal/parent cycles at the test boundary rather than
    # during a later native Qt model reset or paint operation.
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    gc.collect()
    if qt_application.styleSheet() != previous_stylesheet:
        qt_application.setStyleSheet(previous_stylesheet)
    if enabled:gc.enable()
