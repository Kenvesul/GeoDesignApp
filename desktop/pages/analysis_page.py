"""The common part of the five analysis pages: inputs, run in the background, results and export."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QThreadPool, Slot
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

import api
from api import guards
from desktop.widgets.export_bar import ExportBar
from desktop.widgets.layer_table import LEVEL_LAYERS, LayerTable
from desktop.widgets.plot_canvas import PlotCanvas
from desktop.widgets.result_badge import ResultBadge
from desktop.widgets.soil_picker import SoilPicker
from desktop.workers import AnalysisWorker

SOIL_KEYS = ("gamma", "phi_k", "c_k")


def result_table(headers, rows: int = 0) -> QTableWidget:
    table = QTableWidget(rows, len(headers))
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    table.setHorizontalHeaderLabels(list(headers))
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    return table


def fill_table(table: QTableWidget, rows) -> None:
    table.setRowCount(len(rows))
    for row, values in enumerate(rows):
        for column, value in enumerate(values):
            text = str(value)
            table.setItem(row, column, QTableWidgetItem("∞" if text == "inf" else text))


class AnalysisPage(QWidget):
    """A page adds its inputs in _build_inputs, collects them in _build_payload and shows a result in _show.

    Each input is kept under its name in api.py, which is also its name in project files. Only a result that
    belongs to the current inputs is shown or exported.
    """

    NAME = ""                          # name of the tab, also used in project files
    KIND = ""                          # name in api.py and core/guards.py
    TITLE = ""
    BUSY = "Calculating…"
    PRESETS: dict[str, dict] = {}
    PRESET_LABELS = "Preset", "Select preset…"
    FILES = "report", "picture"        # suggested file names
    VALUES: dict[str, str] = {}        # results in the summary: key and label
    TABLE: tuple[str, ...] = ()        # columns of the table with both combinations

    def __init__(self, status_callback=None):
        super().__init__()
        self._status_callback = status_callback
        self._project_meta: dict = {}
        self._national_annex = None
        self._revision, self._running = 0, False
        self.last_result: dict | None = None
        self.last_plot_png: bytes | None = None
        self.fields: dict[str, QLineEdit] = {}
        self.texts: dict[str, QPlainTextEdit] = {}
        self.choices: dict[str, QComboBox] = {}
        self.flags: dict = {}
        self.layers: LayerTable | None = None
        self.soil_picker: SoilPicker | None = None
        self._tips: dict[str, str] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        splitter = QSplitter()
        root.addWidget(splitter, 1)
        splitter.addWidget(self._input_panel())
        splitter.addWidget(self._result_panel())
        splitter.setSizes([460, 880])
        self._defaults = self.export_state()
        self._push_status("Idle", f"No {self.NAME.lower()} run yet.", None)

    # ── What a page adds ─────────────────────────────────────────────────────

    def _build_inputs(self) -> None:
        raise NotImplementedError

    def _build_payload(self) -> dict:
        raise NotImplementedError

    def _show(self, result: dict) -> str:
        """Fill the page with a result. Returns one line for the dashboard."""
        raise NotImplementedError

    def _build_output(self) -> QWidget:
        """The drawing, or tabs with the drawing and more."""
        return self.plot_canvas

    # ── Building blocks ──────────────────────────────────────────────────────

    def _input_panel(self) -> QScrollArea:
        panel = QWidget()
        self._inputs = QVBoxLayout(panel)
        self._inputs.setContentsMargins(4, 4, 8, 4)
        self._inputs.setSpacing(10)
        heading = QLabel(self.TITLE)
        heading.setObjectName("pageTitle")
        self._inputs.addWidget(heading)

        label, prompt = self.PRESET_LABELS
        self.preset_combo = QComboBox()
        self.preset_combo.addItem(prompt, None)
        for name, state in self.PRESETS.items():
            self.preset_combo.addItem(name, state)
        self.preset_combo.currentIndexChanged.connect(self._apply_preset)
        row = QHBoxLayout()
        row.addWidget(QLabel(label))
        row.addWidget(self.preset_combo, 1)
        self._inputs.addLayout(row)

        self._build_inputs()

        self.run_button = QPushButton(f"Run {self.NAME} Analysis")
        self.run_button.setObjectName("primaryButton")
        self.run_button.clicked.connect(self.run_analysis)
        row = QHBoxLayout()
        row.addWidget(self.run_button)
        row.addStretch(1)
        self._inputs.addLayout(row)
        self._inputs.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        return scroll

    def _result_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(6, 0, 0, 0)
        layout.setSpacing(10)

        self.result_badge = ResultBadge()
        self.warning_label = QLabel("None")
        self.warning_label.setWordWrap(True)
        self.values = {key: QLabel("-") for key in self.VALUES}
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        shown = [("Status", self.result_badge), *((self.VALUES[key], label) for key, label in self.values.items())]
        for number, (text, widget) in enumerate(shown):
            row, column = divmod(number, 2)
            alone = number == len(shown) - 1 and column == 0
            grid.addWidget(QLabel(text), row, 2 * column)
            grid.addWidget(widget, row, 2 * column + 1, 1, 3 if alone else 1)
        grid.addWidget(QLabel("Notes / Warnings"), grid.rowCount(), 0)
        grid.addWidget(self.warning_label, grid.rowCount() - 1, 1, 1, 3)
        layout.addLayout(grid)

        self.plot_canvas = PlotCanvas()
        layout.addWidget(self._build_output(), 1)
        self.results_table = result_table(self.TABLE, 2)
        self.results_table.setMaximumHeight(112)
        layout.addWidget(self.results_table)
        self.export_bar = ExportBar(self.export_pdf, self.export_docx, self.export_png, self._extra_export())
        self.export_bar.set_enabled_state(False)
        layout.addWidget(self.export_bar)
        return panel

    def _extra_export(self) -> tuple | None:
        return None

    def _form(self, title: str, rows, flag: str | None = None) -> QFormLayout:
        """A box with rows of (label, widget) or one wide widget. With a flag the box can be switched on and off."""
        group = QGroupBox(title)
        form = QFormLayout(group)
        form.setSpacing(6)
        for row in rows:
            form.addRow(*row) if isinstance(row, tuple) else form.addRow(row)
        if flag:
            group.setCheckable(True)
            group.setChecked(False)
            self._flag(flag, group)
        self._inputs.addWidget(group)
        return form

    def _field(self, key: str, text: str = "", hint: str = "", tip: str = "") -> QLineEdit:
        """A number. The limits from core/guards.py are shown as a tooltip and doubtful entries are marked."""
        field = self.fields[key] = QLineEdit(text)
        field.setPlaceholderText(hint)
        self._tips[key] = tip
        field.textChanged.connect(self.invalidate_result)
        field.textChanged.connect(lambda _text: self._mark_field(key))
        self._mark_field(key)
        return field

    def _text(self, key: str, text: str, height: int) -> QPlainTextEdit:
        field = self.texts[key] = QPlainTextEdit(text)
        field.setMaximumHeight(height)
        field.textChanged.connect(self.invalidate_result)
        return field

    def _choice(self, key: str, options: dict[str, str], action=None) -> QComboBox:
        combo = self.choices[key] = QComboBox()
        for value, text in options.items():
            combo.addItem(text, value)
        combo.currentIndexChanged.connect(self.invalidate_result)
        if action:
            combo.currentIndexChanged.connect(lambda _index: action())
        return combo

    def _flag(self, key: str, widget):
        self.flags[key] = widget
        widget.toggled.connect(self.invalidate_result)
        return widget

    def _layer_table(self, *args, **options) -> LayerTable:
        self.layers = LayerTable(*args, **options)
        self.layers.changed.connect(self.invalidate_result)
        return self.layers

    def _soil_rows(self, gamma: str, phi: str) -> list[tuple]:
        self.soil_picker = SoilPicker()
        self.soil_picker.currentIndexChanged.connect(self._apply_soil)
        rows = [("Library preset", self.soil_picker), ("Unit weight γ (kN/m³)", self._field("gamma", gamma)),
                ("Friction angle φ'k (°)", self._field("phi_k", phi)), ("Cohesion c'k (kPa)", self._field("c_k", "0.0"))]
        for key in SOIL_KEYS:           # a changed value is no longer that library soil
            self.fields[key].textEdited.connect(self._check_soil)
        return rows

    def _soil_profile(self, title: str, one: str, several: str, soil: list[tuple], layers: list[dict]) -> None:
        """Either one soil or a table of level layers."""
        self._soil_widgets = [widget for _label, widget in soil]
        table = self._layer_table(LEVEL_LAYERS, layers, {"gamma": 19.0, "phi_k": 25.0, "c_k": 10.0})
        choice = self._choice("soil_model", {"homogeneous": one, "layered": several}, self._soil_model_changed)
        self._soil_form = self._form(title, [("Profile type", choice), *soil, table])
        self._soil_model_changed()

    def _is_layered(self) -> bool:
        return self.choices["soil_model"].currentData() == "layered"

    def _soil_model_changed(self) -> None:
        for widget in self._soil_widgets:
            self._soil_form.setRowVisible(widget, not self._is_layered())
        self._soil_form.setRowVisible(self.layers, self._is_layered())

    # ── Inputs ───────────────────────────────────────────────────────────────

    def set_national_annex(self, profile) -> None:
        self.invalidate_result()
        self._national_annex = profile

    def _design_inputs(self) -> dict:
        return {} if self._national_annex is None else {"national_annex": self._national_annex}

    def _mark_field(self, key: str) -> None:
        limit, field = guards.LIMITS[self.KIND][key], self.fields[key]
        error, warning = guards.check_number(limit, field.text())
        field.setToolTip("\n\n".join(filter(None, (error or warning, self._tips[key], guards.range_text(limit)))))
        state = "error" if error else "unusual" if warning else ""
        if (field.property("inputState") or "") != state:
            field.setProperty("inputState", state)
            field.style().unpolish(field)
            field.style().polish(field)

    def _numbers(self, *keys: str, required: bool = False) -> dict[str, float]:
        """Read fields as numbers. Blank fields are left out, never guessed."""
        values, errors = {}, []
        for key in keys:
            text = self.fields[key].text()
            if guards.is_blank(text) and not required:
                continue
            try:
                values[key] = guards.read_number(text, guards.LIMITS[self.KIND][key].label)
            except ValueError as exc:
                errors.append(str(exc))
        if errors:
            raise ValueError("\n".join(errors))
        return values

    def _apply_preset(self) -> None:
        if state := self.preset_combo.currentData():
            self.load_state(state)

    def _apply_soil(self) -> None:
        self.invalidate_result()
        if soil := self.soil_picker.selected_soil():
            for key in SOIL_KEYS:
                self.fields[key].setText(str(soil.get(key, 0)))

    def _check_soil(self) -> None:
        """The name of a library soil belongs to its values. With other values it must not be in a report."""
        soil = self.soil_picker.selected_soil()
        if soil and any(self.fields[key].text() != str(soil.get(key, 0)) for key in SOIL_KEYS):
            self.soil_picker.setCurrentIndex(0)

    def _soil_name(self, default: str = "") -> str:
        return self.soil_picker.currentText() if self.soil_picker.selected_soil() else default

    def export_state(self) -> dict:
        state = {key: combo.currentData() for key, combo in self.choices.items()}
        state |= {key: widget.isChecked() for key, widget in self.flags.items()}
        state |= {key: text.toPlainText() for key, text in self.texts.items()}
        state |= {key: field.text() for key, field in self.fields.items()}
        if self.layers:
            state["layers"] = self.layers.read()
        if self.soil_picker:
            state["soil_name"] = self._soil_name()
        return state

    def load_state(self, state: dict) -> None:
        """Set every input. One that is not in the state gets its start value, never the value shown before."""
        self.invalidate_result()
        state = {**self._defaults, **state}
        if self.layers:
            self.layers.load(state["layers"] or self._defaults["layers"])
        for key, combo in self.choices.items():
            combo.setCurrentIndex(combo.findData(state[key]))
        for key, widget in self.flags.items():
            widget.setChecked(bool(state[key]))
        for key, text in self.texts.items():
            text.setPlainText(str(state[key]))
        for key, field in self.fields.items():
            field.setText("" if state[key] is None else str(state[key]))
        if self.soil_picker:
            with QSignalBlocker(self.soil_picker):
                self.soil_picker.setCurrentIndex(max(0, self.soil_picker.findText(state["soil_name"] or " ")))
            self._check_soil()

    # ── Run ──────────────────────────────────────────────────────────────────

    def _push_status(self, status: str, summary: str, passes: bool | None) -> None:
        if self._status_callback:
            self._status_callback(self.NAME, {"status": status, "summary": summary, "passes": passes})

    @Slot()
    def invalidate_result(self) -> None:
        self._revision += 1
        if self.last_result is None and not self._running:
            return
        self._running = False
        self._clear_result()
        self.run_button.setEnabled(True)
        self.result_badge.set_pass_state(None)
        self._push_status("Idle", "Inputs changed. Run again.", None)

    def _clear_result(self) -> None:
        self.last_result = self.last_plot_png = None
        self.export_bar.set_enabled_state(False)
        self.results_table.clearContents()
        for label in (*self.values.values(), self.warning_label):
            label.setText("-")
        self.plot_canvas.show_message("No current result.")

    def run_analysis(self) -> None:
        self.invalidate_result()
        self._clear_result()
        self.result_badge.set_pass_state(None)
        try:
            payload = self._build_payload()
            if errors := getattr(api, f"validate_{self.KIND}_params")(payload):
                raise ValueError("\n".join(errors))
        except Exception as exc:
            self.result_badge.set_pass_state(False)
            self.result_badge.setText("INPUT ERROR")
            self._push_status("Input Error", str(exc), False)
            QMessageBox.warning(self, f"Invalid {self.NAME} Input", str(exc))
            return

        self.run_button.setEnabled(False)
        self.result_badge.set_running()
        self.plot_canvas.show_message(self.BUSY)
        self._push_status("Running", self.BUSY, None)
        self._start_worker(payload)

    def _start_worker(self, payload: dict) -> None:
        self._revision += 1
        self._running = True
        worker = AnalysisWorker(self._run_request, payload, self._revision)
        worker.signals.finished.connect(self._receive_result)
        worker.signals.failed.connect(self._receive_error)
        QThreadPool.globalInstance().start(worker)

    def _run_request(self, payload: dict) -> dict:
        """Runs in another thread, so it must not touch the page."""
        result = getattr(api, f"run_{self.KIND}_analysis")(payload)
        if result.get("ok"):
            result["plot_png"] = self._picture(api.export_plot_png, result)
        return result

    @staticmethod
    def _picture(export, result: dict) -> bytes | None:
        try:
            return export(result, dpi=130)
        except Exception:      # the numbers still count; the page says that there is no drawing
            return None

    @Slot(int, object)
    def _receive_result(self, revision, result) -> None:
        if revision == self._revision:
            self._running = False
            self._on_result(result)

    @Slot(int, str)
    def _receive_error(self, revision, message) -> None:
        if revision == self._revision:
            self._running = False
            self._on_failure(message)

    # ── Result ───────────────────────────────────────────────────────────────

    def _on_result(self, result: dict) -> None:
        self.run_button.setEnabled(True)
        if not result.get("ok"):
            self._on_failure(result.get("error") or "Analysis failed")
            return
        self.last_result = {key: value for key, value in result.items() if not key.endswith("_png")}
        self.last_plot_png = result.get("plot_png")
        self._draw(self.plot_canvas, self.last_plot_png)
        self.warning_label.setText(self._bullets(result.get("warnings")))
        status, passes = self._show_status(result)
        summary = self._show(result)
        self.export_bar.set_enabled_state(True)
        self._push_status(status, summary, passes)

    def _show_status(self, result: dict) -> tuple[str, bool | None]:
        status = guards.result_status(result)
        self.result_badge.set_status(status)
        return status, result.get("passes")

    def _on_failure(self, message: str) -> None:
        self._clear_result()
        self.run_button.setEnabled(True)
        self.result_badge.set_pass_state(False)
        self.result_badge.setText("NO RESULT")
        self.warning_label.setText(message)
        self.plot_canvas.show_message(f"{self.NAME} analysis failed.")
        self._push_status("Error", message, False)
        QMessageBox.critical(self, f"{self.NAME} Analysis Error", message)

    @staticmethod
    def _bullets(warnings) -> str:
        return "\n".join(f"• {w}" for w in warnings or []) or "None"

    @staticmethod
    def _draw(canvas: PlotCanvas, png: bytes | None) -> None:
        canvas.show_png_bytes(png) if png else canvas.show_message("No drawing available for this result.")

    # ── Export ───────────────────────────────────────────────────────────────

    def apply_project_meta(self, meta: dict) -> None:
        self._project_meta = dict(meta)

    def _meta(self) -> dict:
        return {**self._project_meta, "project": self._project_meta.get("project") or "GeoDesignApp"}

    def _save(self, name: str, ending: str, kind: str, write) -> None:
        path, _ = QFileDialog.getSaveFileName(self, f"Save {ending.upper()}", f"{name}.{ending}", f"{kind} (*.{ending})")
        if not path:
            return
        try:
            write(path)
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    def _save_picture(self, png: bytes | None, name: str) -> None:
        if png:
            self._save(name, "png", "PNG Files", lambda path: Path(path).write_bytes(png))

    def export_pdf(self) -> None:
        if self.last_result:
            self._save(self.FILES[0], "pdf", "PDF Files", lambda path: api.export_pdf(self.last_result, path, **self._meta()))

    def export_docx(self) -> None:
        if self.last_result:
            self._save(self.FILES[0], "docx", "Word Files", lambda path: api.export_docx(self.last_result, path, **self._meta()))

    def export_png(self) -> None:
        self._save_picture(self.last_plot_png, self.FILES[1])
