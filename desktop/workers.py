from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Signal, Slot
from PySide6.QtWidgets import QComboBox, QGroupBox, QLineEdit, QPlainTextEdit, QTableWidget, QWidget


class WorkerSignals(QObject):
    """Signals emitted by AnalysisWorker."""

    finished = Signal(int, object)
    failed = Signal(int, str)


class AnalysisWorker(QRunnable):
    """Run a callable off the UI thread and emit either a result or an error."""

    def __init__(self, fn, payload, revision):
        super().__init__()
        self.revision = revision
        self.fn = fn
        self.payload = payload
        self.signals = WorkerSignals()

    @Slot()
    def run(self) -> None:
        try:
            result = self.fn(self.payload)
        except Exception as exc:  # pragma: no cover - defensive Qt boundary
            self.signals.failed.emit(self.revision, str(exc))
            return
        self.signals.finished.emit(self.revision, result)


class AnalysisPage(QWidget):
    """Only display or export a result for the current revision of the inputs."""

    _revision = 0
    _running = False

    def _watch_inputs(self, panel):
        for widget in panel.findChildren(QLineEdit):
            widget.textChanged.connect(self.invalidate_result)
        for widget in panel.findChildren(QPlainTextEdit):
            widget.textChanged.connect(self.invalidate_result)
        for widget in panel.findChildren(QComboBox):
            if not isinstance(widget.parentWidget().parentWidget(), QTableWidget):
                widget.currentIndexChanged.connect(self.invalidate_result)
        for widget in panel.findChildren(QGroupBox):
            widget.toggled.connect(self.invalidate_result)
        for table in panel.findChildren(QTableWidget):
            table.itemChanged.connect(self.invalidate_result)
            table.model().rowsInserted.connect(self.invalidate_result)
            table.model().rowsRemoved.connect(self.invalidate_result)

    @Slot()
    def invalidate_result(self):
        self._revision += 1
        if self.last_result is None and not self._running:
            return
        self._running = False
        self._clear_result()
        self.run_button.setEnabled(True)
        self.result_badge.set_pass_state(None)
        self._push_status("Idle", "Inputs changed. Run again.", None)

    def _start_worker(self, payload):
        self._revision += 1
        self._running = True
        worker = AnalysisWorker(self._run_request, payload, self._revision)
        worker.signals.finished.connect(self._receive_result)
        worker.signals.failed.connect(self._receive_error)
        self.thread_pool.start(worker)

    @Slot(int, object)
    def _receive_result(self, revision, result):
        if revision == self._revision:
            self._running = False
            self._on_result(result)

    @Slot(int, str)
    def _receive_error(self, revision, message):
        if revision == self._revision:
            self._running = False
            self._on_failure(message)

