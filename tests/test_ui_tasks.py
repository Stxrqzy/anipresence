import threading

from PySide6.QtCore import QObject, QCoreApplication, QEvent, QEventLoop, QThread, QTimer

from src.ui.tasks import LatestTask


def test_worker_results_are_delivered_on_gui_thread_and_timer_stops(qt_application):
    task = LatestTask()
    loop = QEventLoop()
    completed = []
    task.completed.connect(lambda token, result: (completed.append((token, result, QThread.currentThread())), loop.quit()))
    worker_thread = []
    def work():
        worker_thread.append(threading.get_ident())
        return {"value": 42}
    task.submit("one", work)
    QTimer.singleShot(3000, loop.quit)
    loop.exec()
    assert completed == [("one", {"value": 42}, qt_application.thread())]
    assert worker_thread[0] != threading.get_ident()
    assert not task.running and not task._delivery.isActive()
    task.deleteLater()


def test_deleted_parent_drops_inflight_result_and_never_starts_pending_work(qt_application):
    parent = QObject()
    task = LatestTask(parent)
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    delivered, pending = [], []
    task.completed.connect(lambda *args: delivered.append(args))
    def work():
        entered.set()
        assert release.wait(3)
        finished.set()
        return {"value": "Late result"}
    task.submit("old", work)
    assert entered.wait(3)
    task.submit("new", lambda: pending.append(True))
    parent.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    release.set()
    assert finished.wait(3)
    qt_application.processEvents()
    assert not delivered and not pending
