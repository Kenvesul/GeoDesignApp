"""Run a calculation outside the window's own thread."""
from PySide6.QtCore import QObject, QRunnable, Signal, Slot


class WorkerSignals(QObject):
    finished = Signal(int, object)
    failed = Signal(int, str)


class AnalysisWorker(QRunnable):
    """Call fn(payload) and send back the result, or the error, with the revision of the inputs it belongs to."""

    def __init__(self, fn, payload, revision):
        super().__init__()
        self.fn, self.payload, self.revision = fn, payload, revision
        self.signals = WorkerSignals()

    @Slot()
    def run(self) -> None:
        try:
            result = self.fn(self.payload)
        except Exception as exc:  # pragma: no cover - defensive Qt boundary
            self.signals.failed.emit(self.revision, str(exc))
            return
        self.signals.finished.emit(self.revision, result)
