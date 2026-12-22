from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStatusBar,
    QTabWidget,
)

import api
from desktop import project_file
from desktop.annex_dialog import AnnexDialog
from desktop.pages.foundation_page import FoundationPage
from desktop.pages.pile_page import PilePage
from desktop.pages.project_dashboard import ProjectDashboard
from desktop.pages.sheet_pile_page import SheetPilePage
from desktop.pages.slope_page import SlopePage
from desktop.pages.wall_page import WallPage
from desktop.theme import build_palette, build_stylesheet
from desktop.workers import FINISHED


def _prefs_path() -> Path:
    return Path.home() / ".designapp" / "prefs.json"


def _load_prefs() -> dict:
    try:
        return json.loads(_prefs_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_prefs(data: dict) -> None:
    try:
        path = _prefs_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        # Read-only home directory or restricted environment: apply theme in-memory only
        pass


class MainWindow(QMainWindow):
    """Top-level GeoDesignApp desktop shell with project management & EC7 suite."""

    def __init__(self, app):
        super().__init__()
        self._app = app
        self._prefs = _load_prefs()
        self._dark_mode = bool(self._prefs.get("dark_mode", False))
        self._project_path: Path | None = None
        self._running_modules: set[str] = set()
        self._national_annex = None

        self.setWindowTitle("GeoDesignApp — Eurocode 7 Geotechnical Suite")
        self.resize(1440, 900)
        self._apply_theme(self._dark_mode)

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        self._build_status_bar()

        self.dashboard_page = ProjectDashboard()
        updater = self._on_module_status
        self.slope_page = SlopePage(updater)
        self.foundation_page = FoundationPage(updater)
        self.wall_page = WallPage(updater)
        self.pile_page = PilePage(updater)
        self.sheet_pile_page = SheetPilePage(updater)

        self._pages = {
            "Slope": self.slope_page,
            "Foundation": self.foundation_page,
            "Wall": self.wall_page,
            "Pile": self.pile_page,
            "Sheet Pile": self.sheet_pile_page,
        }

        self.tabs.addTab(self.dashboard_page, "Dashboard")
        self.tabs.addTab(self.slope_page, "Slope")
        self.tabs.addTab(self.foundation_page, "Foundation")
        self.tabs.addTab(self.wall_page, "Wall")
        self.tabs.addTab(self.pile_page, "Pile")
        self.tabs.addTab(self.sheet_pile_page, "Sheet Pile")

        # Dashboard signals
        self.dashboard_page.navigate_requested.connect(self._open_tab_by_name)
        self.dashboard_page.metadata_changed.connect(self._sync_metadata_to_pages)
        self.dashboard_page.run_all_requested.connect(self.run_all_analyses)
        self.dashboard_page.load_sample_requested.connect(self.load_sample_project)
        self.dashboard_page.export_project_pdf_requested.connect(self.export_project_pdf)

        self._build_menu()
        self._project_template = self.export_project_state()
        self._sync_metadata_to_pages(self.dashboard_page.get_metadata())
        self._saved_state = self._project_template

    # ── Status bar & Menus ───────────────────────────────────────────────────

    def _build_status_bar(self) -> None:
        sb = QStatusBar(self)
        self.setStatusBar(sb)
        self.progress_bar = QProgressBar()
        self.progress_bar.setMaximumWidth(180)
        self.progress_bar.setRange(0, 0)
        self.progress_bar.hide()
        sb.addPermanentWidget(self.progress_bar)
        self.ai_label = QLabel(api.AI_LABEL)
        self.ai_label.setStyleSheet("background: #B91C1C; color: white; font-weight: bold; padding: 3px 8px;")
        sb.addPermanentWidget(self.ai_label)
        self.annex_button = QPushButton("DA1: EN recommended values")
        self.annex_button.clicked.connect(self._edit_annex)
        sb.addPermanentWidget(self.annex_button)
        sb.showMessage("Ready — Eurocode 7 (EN 1997-1:2004) & TBDY 2018")

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("File")

        new_act = QAction("New Project", self)
        new_act.setShortcut(QKeySequence.New)
        new_act.triggered.connect(self.new_project)
        file_menu.addAction(new_act)

        open_act = QAction("Open Project (.geoproj)…", self)
        open_act.setShortcut(QKeySequence.Open)
        open_act.triggered.connect(self.open_project)
        file_menu.addAction(open_act)

        save_act = QAction("Save Project", self)
        save_act.setShortcut(QKeySequence.Save)
        save_act.triggered.connect(self.save_project)
        file_menu.addAction(save_act)

        save_as_act = QAction("Save Project As…", self)
        save_as_act.setShortcut(QKeySequence.SaveAs)
        save_as_act.triggered.connect(self.save_project_as)
        file_menu.addAction(save_as_act)

        file_menu.addSeparator()

        export_pdf_act = QAction("Export Unified Project PDF…", self)
        export_pdf_act.setShortcut(QKeySequence("Ctrl+E"))
        export_pdf_act.triggered.connect(self.export_project_pdf)
        file_menu.addAction(export_pdf_act)

        file_menu.addSeparator()

        exit_act = QAction("Exit", self)
        exit_act.setShortcut(QKeySequence.Quit)
        exit_act.triggered.connect(self.close)
        file_menu.addAction(exit_act)

        analysis_menu = self.menuBar().addMenu("Analysis")

        run_active_act = QAction("Run Active Analysis", self)
        run_active_act.setShortcut(QKeySequence("Ctrl+R"))
        run_active_act.triggered.connect(self.run_active_analysis)
        analysis_menu.addAction(run_active_act)

        run_all_act = QAction("Run All Modules", self)
        run_all_act.triggered.connect(self.run_all_analyses)
        analysis_menu.addAction(run_all_act)

        analysis_menu.addSeparator()
        analysis_menu.addAction("National Annex...", self._edit_annex)

        sample_act = QAction("Load Sample EC7 Benchmark Project", self)
        sample_act.triggered.connect(self.load_sample_project)
        analysis_menu.addAction(sample_act)

        view_menu = self.menuBar().addMenu("View")

        self.theme_action = QAction("Dark Mode", self)
        self.theme_action.setCheckable(True)
        self.theme_action.setChecked(self._dark_mode)
        self.theme_action.setShortcut(QKeySequence("Ctrl+D"))
        self.theme_action.toggled.connect(self._toggle_theme)
        view_menu.addAction(self.theme_action)

        help_menu = self.menuBar().addMenu("Help")
        ec7_act = QAction("EC7 & TBDY 2018 Quick Reference", self)
        ec7_act.triggered.connect(self._show_standards_reference)
        help_menu.addAction(ec7_act)

        about_act = QAction("About GeoDesignApp", self)
        about_act.triggered.connect(self._show_about)
        help_menu.addAction(about_act)

    # ── Theme ────────────────────────────────────────────────────────────────

    def _apply_theme(self, dark: bool) -> None:
        self._app.setPalette(build_palette(dark=dark))
        self._app.setStyleSheet(build_stylesheet(dark=dark))

    def _toggle_theme(self, checked: bool) -> None:
        self._dark_mode = checked
        self._apply_theme(checked)
        self._prefs["dark_mode"] = checked
        _save_prefs(self._prefs)

    # ── Module status & navigation ───────────────────────────────────────────

    def _on_module_status(self, name: str, state: dict) -> None:
        self.dashboard_page.update_analysis(name, state)
        status = state.get("status", "")
        if status == "Running":
            self._running_modules.add(name)
        else:
            self._running_modules.discard(name)

        if self._running_modules:
            self.progress_bar.show()
            running_list = ", ".join(sorted(self._running_modules))
            self.statusBar().showMessage(f"Running: {running_list}…")
        else:
            self.progress_bar.hide()
            if status in FINISHED:
                self.statusBar().showMessage(f"{name}: {status} — {state.get('summary', '')}")
            elif status in ("Error", "Input Error"):
                self.statusBar().showMessage(f"{name}: {status}")

    def _open_tab_by_name(self, name: str) -> None:
        for i in range(self.tabs.count()):
            if self.tabs.tabText(i) == name:
                self.tabs.setCurrentIndex(i)
                return

    def _sync_metadata_to_pages(self, meta: dict) -> None:
        for page in self._pages.values():
            if hasattr(page, "apply_project_meta"):
                page.apply_project_meta(meta)

    # ── Execution helpers ────────────────────────────────────────────────────

    def run_active_analysis(self) -> None:
        current = self.tabs.currentWidget()
        if hasattr(current, "run_analysis"):
            current.run_analysis()
        else:
            self.run_all_analyses()

    def run_all_analyses(self) -> None:
        self._sync_metadata_to_pages(self.dashboard_page.get_metadata())
        for page in self._pages.values():
            if hasattr(page, "run_analysis"):
                page.run_analysis()

    # ── Project Save / Load (.geoproj) ───────────────────────────────────────

    def _edit_annex(self) -> None:
        dialog = AnnexDialog(self._national_annex, self)
        if dialog.exec():
            self._set_annex(dialog.profile)

    def _set_annex(self, profile) -> None:
        checked = api.get_design_basis(profile)
        selected = checked if profile is not None else None
        if selected == self._national_annex:
            return
        self._national_annex = selected
        prefix = "DA1: " if not selected else f"DA1 {checked['jurisdiction']} (project): "
        self.annex_button.setText(prefix + checked["name"][:38].replace("&", "&&"))
        for page in self._pages.values():
            page.set_national_annex(selected)
        self.statusBar().showMessage("Design factors changed. Run the checks again.")

    def export_project_state(self) -> dict:
        modules = {}
        for name, page in self._pages.items():
            if hasattr(page, "export_state"):
                modules[name] = page.export_state()
        return {
            "schema": project_file.SCHEMA,
            "metadata": self.dashboard_page.get_metadata(),
            "national_annex": api.get_design_basis(self._national_annex) if self._national_annex else None,
            "modules": modules,
        }

    def load_project_state(self, data: dict) -> None:
        project = project_file.validate(data, self._project_template)
        self._set_annex(project["national_annex"])
        self.dashboard_page.set_metadata(project["metadata"])
        self._sync_metadata_to_pages(self.dashboard_page.get_metadata())
        for name, page in self._pages.items():
            page.preset_combo.setCurrentIndex(0)
            if hasattr(page, "soil_picker"):
                page.soil_picker.setCurrentIndex(0)
            page.load_state(project["modules"][name])

    def has_unsaved_changes(self) -> bool:
        return self.export_project_state() != self._saved_state

    def _may_discard(self) -> bool:
        """Ask before inputs are lost. False means: stop and change nothing."""
        if not self.has_unsaved_changes():
            return True
        answer = QMessageBox.question(
            self, "Unsaved changes",
            "This project has changes that are not saved. Save them first?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if answer == QMessageBox.Save:
            self.save_project()
            return not self.has_unsaved_changes()       # still there if saving was cancelled or failed
        return answer == QMessageBox.Discard

    def closeEvent(self, event) -> None:
        if self._may_discard():
            super().closeEvent(event)
        else:
            event.ignore()

    def new_project(self) -> None:
        if not self._may_discard():
            return
        fresh = dict(self._project_template, metadata={
            "project": "Untitled Geotechnical Project", "job_ref": "", "client": "",
            "calc_by": "", "checked_by": "",
        })
        self.load_project_state(fresh)
        self._saved_state = self.export_project_state()
        self._project_path = None
        self.setWindowTitle("GeoDesignApp — Eurocode 7 Geotechnical Suite")
        self.statusBar().showMessage("Started new project.")

    def _project_error(self, action, exc):
        message = QMessageBox(QMessageBox.Critical, f"{action} Error", "", parent=self)
        message.setTextFormat(Qt.PlainText)
        message.setText(f"Could not {action.lower()} project:\n{exc}")
        message.exec()

    def _save_to(self, path: Path) -> None:
        state = self.export_project_state()
        try:
            project_file.save(path, state, self._project_template)
        except (OSError, ValueError, TypeError, OverflowError) as exc:
            self._project_error("Save", exc)
            return
        self._saved_state = state
        self._project_path = path
        self.setWindowTitle(f"GeoDesignApp — {path.name}")
        self.statusBar().showMessage(f"Saved project to {path}")

    def save_project(self) -> None:
        if self._project_path is None:
            self.save_project_as()
            return
        self._save_to(self._project_path)

    def save_project_as(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save GeoDesignApp Project", "project.geoproj",
            "GeoDesignApp Project (*.geoproj);;JSON Files (*.json)",
        )
        if not path:
            return
        self._save_to(Path(path))

    def open_project(self) -> None:
        if not self._may_discard():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Open GeoDesignApp Project", "",
            "GeoDesignApp Project (*.geoproj *.json);;All Files (*)",
        )
        if not path:
            return
        try:
            data = project_file.read(Path(path))
            self.load_project_state(data)
            self._saved_state = self.export_project_state()
            self._project_path = Path(path)
            self.setWindowTitle(f"GeoDesignApp — {self._project_path.name}")
            self.statusBar().showMessage(f"Loaded project from {self._project_path}")
            added = project_file.missing_factors(data)
            if added:
                QMessageBox.warning(
                    self, "Check National Annex",
                    "This project was saved before these design factors existed: "
                    + ", ".join(f"{key} = {value:g}" for key, value in added.items())
                    + ".\nThe EN values were filled in. Check them under Analysis > National Annex.")
        except Exception as exc:
            self._project_error("Open", exc)

    def load_sample_project(self) -> None:
        if not self._may_discard():
            return
        sample = {
            "metadata": {
                "project": "EC7 Benchmark Demonstration Project",
                "job_ref": "EC7-DEMO-01",
                "client": "Civil Infrastructure Authority",
                "calc_by": "GEO",
                "checked_by": "QA",
            },
            "modules": {
                "Slope": {
                    "soil_model": "layered",
                    "slope_points": "0,10\n20,10\n40,0\n60,0",
                    "layers": [
                        {"soil_name": "Upper Clay", "gamma": 20.0, "phi_k": 29.0, "c_k": 49.0, "depth_bottom": 4.0},
                        {"soil_name": "Weak Clay", "gamma": 19.0, "phi_k": 20.0, "c_k": 6.0, "depth_bottom": None},
                    ],
                    "water_mode": "ru",
                    "ru": 0.0,
                    "surcharge_kpa": 15.0,
                    "noncircular": True,
                    "n_cx": 12,
                    "n_cy": 12,
                    "n_r": 8,
                    "num_slices": 24,
                },
                "Foundation": {
                    "gamma": 18.0, "phi_k": 30.0, "c_k": 0.0,
                    "B": 2.0, "L": 3.0, "Df": 1.0,
                    "Gk": 350.0, "Qk": 120.0, "Hk": 0.0,
                    "Es_kpa": 15000.0, "nu": 0.3, "s_lim": 0.025,
                },
                "Wall": {
                    "gamma": 18.0, "phi_k": 30.0, "c_k": 0.0,
                    "H_wall": 4.0, "B_base": 3.0, "B_toe": 0.8,
                    "t_stem_base": 0.4, "t_stem_top": 0.3, "t_base": 0.5, "cover_front": 0.5,
                    "surcharge_kpa": 10.0, "wall_type": "cantilever",
                },
                "Pile": {
                    "pile_type": "driven", "material": "concrete",
                    "diameter": 0.6, "length": 15.0, "Gk": 900.0, "Qk": 250.0,
                    "layers": [
                        {"label": "Firm Clay", "soil_type": "clay", "thickness": 6.0, "gamma": 18.5, "phi_k": 0.0, "c_k": 55.0},
                        {"label": "Dense Sand", "soil_type": "sand", "thickness": 9.0, "gamma": 19.5, "phi_k": 35.0, "c_k": 0.0},
                    ],
                },
                "Sheet Pile": {
                    "gamma": 20.0, "phi_k": 38.0, "c_k": 0.0,
                    "h_retained": 6.0, "q": 0.0, "prop_type": "propped_top",
                },
            },
        }
        sample["schema"] = project_file.SCHEMA
        for name, state in sample["modules"].items():
            sample["modules"][name] = {**self._project_template["modules"][name], **state}
        self.load_project_state(sample)
        self._saved_state = self.export_project_state()
        self._project_path = None
        self.setWindowTitle("GeoDesignApp — EC7 Benchmark Demonstration Project")
        self.statusBar().showMessage("Loaded sample EC7 benchmark project across all 5 modules.")

    # ── Unified Project PDF Export ───────────────────────────────────────────

    def export_project_pdf(self) -> None:
        analyses = []
        for name in ("Slope", "Foundation", "Wall", "Pile", "Sheet Pile"):
            page = self._pages[name]
            res = getattr(page, "last_result", None)
            if res and res.get("ok"):
                analyses.append(res)

        if not analyses:
            QMessageBox.information(
                self, "No Completed Analyses",
                "Run at least one analysis module before exporting a unified Project PDF.",
            )
            return

        path, _ = QFileDialog.getSaveFileName(
            self, "Export Unified Project Report (PDF)",
            "GeoDesignApp_Project_Report.pdf", "PDF Files (*.pdf)",
        )
        if not path:
            return

        meta = self.dashboard_page.get_metadata()
        try:
            api.export_project_pdf(
                analyses=analyses,
                out_path=path,
                project=meta["project"],
                job_ref=meta["job_ref"] or "—",
                calc_by=meta["calc_by"] or "GeoDesignApp",
                checked_by=meta["checked_by"] or "—",
                client=meta["client"],
            )
            self.statusBar().showMessage(f"Exported unified project PDF ({len(analyses)} sections) → {path}")
            QMessageBox.information(
                self, "Project PDF Exported",
                f"Unified calculation package ({len(analyses)} module(s)) saved to:\n{path}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", f"Could not export project PDF:\n{exc}")

    # ── Help dialogs ─────────────────────────────────────────────────────────

    def _show_standards_reference(self) -> None:
        reference = api.get_design_basis(self._national_annex)
        values = reference["factors"]
        message = QMessageBox(self)
        message.setWindowTitle("EC7 and TBDY 2018 quick reference")
        message.setTextFormat(Qt.PlainText)
        message.setText(
            f"{reference['standard']} ({reference['jurisdiction']}): {reference['name']}\n{reference['edition']}; {reference['source']}\n"
            f"A1 G/Q: {values['a1_g']}/{values['a1_q']}. A2 G/Q: 1/{values['a2_q']}.\n"
            f"M2 tan(phi)/c/cu: {values['m2_phi']}/{values['m2_c']}/{values['m2_cu']}.\n"
            "Review all applied factors under Analysis > National Annex.\n\n"
            "Slope targets: static 1.30; DA1 circular 1.00; seismic screening 1.10.\n"
            "TBDY 2018 compliance is not assessed. The supplied kh is run with kv upward and downward."
        )
        message.exec()

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "About GeoDesignApp",
            "<h3>GeoDesignApp v3.0</h3>"
            f"<p><b>{api.AI_LABEL}</b></p>"
            "<p>Standalone Eurocode 7 &amp; TBDY 2018 Geotechnical Design Suite.</p>"
            "<p><b>Modules:</b> Slope Stability, Spread Foundations, Retaining Walls, "
            "Axial Pile Capacity, and Embedded Sheet Pile Walls.</p>"
            "<p><b>Architecture:</b> Shared Python engineering kernel (models/ → core/ → api.py) "
            "with threaded PySide6 UI and PDF/DOCX/PNG exporters.</p>"
            "<p><b>Licences:</b> GeoDesignApp is under the MIT License, without warranty. It uses Qt and Qt for Python "
            "(PySide6), copyright The Qt Company Ltd. and other contributors, under the GNU Lesser General Public "
            "License version 3. The LGPL and GPL texts, the Qt source code links and all other notices are in the "
            "Notices folder of the Windows package and in docs/THIRD_PARTY_NOTICES.md.</p>",
        )
