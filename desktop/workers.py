from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Signal, Slot
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QGroupBox, QLineEdit, QMessageBox, QPlainTextEdit, QTableWidget, QWidget,
)

from api import guards

FINISHED = (guards.PASS, guards.FAIL, guards.NOT_ASSESSED, "Calculated", "Review checks")


def cell_value(item):
    """Table cell as a number when it is one, otherwise the raw text for api.py to reject by name."""
    text = item.text().strip() if item else ""
    try:
        return float(text)
    except ValueError:
        return text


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
    _national_annex = None

    def set_national_annex(self, profile):
        self.invalidate_result()
        self._national_annex = profile

    def _design_inputs(self):
        return {} if self._national_annex is None else {"national_annex": self._national_annex}


    # ── Input checks while typing ─────────────────────────────────────────

    def _guard_fields(self, kind: str, fields: dict[str, QLineEdit]) -> None:
        """Show the limits from core/guards.py as tooltips and mark doubtful entries."""
        self._guard_kind, self._fields = kind, fields
        for key, field in fields.items():
            field.textChanged.connect(lambda _text, key=key: self._mark_field(key))
            self._mark_field(key)

    def _mark_field(self, key: str) -> None:
        limit, field = guards.LIMITS[self._guard_kind][key], self._fields[key]
        error, warning = guards.check_number(limit, field.text())
        field.setToolTip("\n\n".join(filter(None, (error or warning, guards.range_text(limit)))))
        state = "error" if error else "unusual" if warning else ""
        if (field.property("inputState") or "") != state:
            field.setProperty("inputState", state)
            field.style().unpolish(field)
            field.style().polish(field)

    def _numbers(self, *keys: str, required: bool = False) -> dict[str, float]:
        """Read fields as numbers. Blank fields are left out, never guessed."""
        values, errors = {}, []
        for key in keys:
            text = self._fields[key].text()
            if guards.is_blank(text) and not required:
                continue
            try:
                values[key] = guards.read_number(text, guards.LIMITS[self._guard_kind][key].label)
            except ValueError as exc:
                errors.append(str(exc))
        if errors:
            raise ValueError("\n".join(errors))
        return values

    def _reject_input(self, name: str, error: Exception) -> None:
        self.result_badge.set_pass_state(False)
        self.result_badge.setText("INPUT ERROR")
        self._push_status("Input Error", str(error), False)
        QMessageBox.warning(self, f"Invalid {name} Input", str(error))

    def _show_status(self, result: dict) -> str:
        status = guards.result_status(result)
        self.result_badge.set_status(status)
        return status

    @staticmethod
    def _bullets(warnings) -> str:
        return "\n".join(f"• {w}" for w in warnings or []) or "None"

    def _watch_inputs(self, panel):
        for widget in panel.findChildren(QLineEdit):
            widget.textChanged.connect(self.invalidate_result)
        for widget in panel.findChildren(QPlainTextEdit):
            widget.textChanged.connect(self.invalidate_result)
        for widget in panel.findChildren(QComboBox):
            if not isinstance(widget.parentWidget().parentWidget(), QTableWidget):
                widget.currentIndexChanged.connect(self.invalidate_result)
        for widget in [*panel.findChildren(QGroupBox), *panel.findChildren(QCheckBox)]:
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

