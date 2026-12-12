"""A bounded worker for interactive queries: one running, one newest pending."""
import threading
import queue
from PySide6.QtCore import QObject, Signal, QTimer


class LatestTask(QObject):
    completed=Signal(object,object)
    def __init__(self,parent=None):
        super().__init__(parent);self.running=False;self.pending=None
        self._results=queue.SimpleQueue()
        self._delivery=QTimer(self)
        self._delivery.setInterval(16)
        self._delivery.timeout.connect(self._drain)

    def submit(self,token,work):
        if self.running:
            self.pending=(token,work)
        else:self._start(token,work)

    def cancel_pending(self):
        self.pending=None

    def _start(self,token,work):
        self.running=True
        results=self._results
        def run():
            try:result=work()
            except Exception as exc:result={"error":str(exc)}
            # Worker code never references a Qt signal or QObject. A parent may
            # delete this task while work finishes; emitting a captured native
            # signal then races QObject destruction. The plain queue remains safe.
            results.put((token,result))
        self._delivery.start()
        threading.Thread(target=run,daemon=True,name="interactive-query").start()

    def _drain(self):
        try:token,result=self._results.get_nowait()
        except queue.Empty:return
        self._delivery.stop()
        self._receive(token,result)

    def _receive(self,token,result):
        self.running=False
        pending,self.pending=self.pending,None
        if pending:self._start(*pending)
        self.completed.emit(token,result)
