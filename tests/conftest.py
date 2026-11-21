"""Keep Qt's process-wide application alive across test modules."""
import os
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
def qt_deferred_deletes(qt_application):
    yield
    # processEvents() alone does not drain deleteLater() without app.exec().
    # Dispose each test's windows/charts before the next global stylesheet change.
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
