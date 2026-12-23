"""Project document safety, including the actual File menu handlers."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QAbstractItemView, QFileDialog, QMessageBox

import api
from desktop import project_file
from desktop.main_window import MainWindow


@pytest.fixture(scope="module")
def window(qapp):
    app = MainWindow(qapp)
    yield app
    app.close()


@pytest.fixture
def state(window):
    window.new_project()
    window.load_sample_project()
    return window.export_project_state()


@pytest.mark.parametrize("change", [
    lambda d: d.update(schema="geodesignapp-project-v2"),
    lambda d: d.pop("schema"),
    lambda d: d.update(metadata=[]),
    lambda d: d["metadata"].update(client=["wrong type"]),
    lambda d: d["metadata"].update(project="A" * 257),
    lambda d: d["metadata"].update(project="bad\x00title"),
    lambda d: d.update(national_annex={}),
    lambda d: d["modules"].pop("Sheet Pile"),
    lambda d: d["modules"].update(Sheet=[]),
    lambda d: d["modules"]["Pile"].update(material="not steel"),
    lambda d: d["modules"]["Pile"].update(layers=["layer"]),
    lambda d: d["modules"]["Pile"].update(layers=[{}] * (project_file.MAX_LAYERS + 1)),
    lambda d: d["modules"]["Pile"]["layers"][0].update(soil_type="mud"),
    lambda d: d["modules"]["Slope"].update(slope_points="12,3\nNaN,5"),
    lambda d: d["modules"]["Slope"].update(slope_points="1,2\n" * (project_file.MAX_POINTS + 1)),
    lambda d: d["modules"]["Slope"].update(water_mode="dry"),
    lambda d: d["modules"]["Slope"].update(tbdy2018_enabled="false"),
    lambda d: d["modules"]["Slope"].update(n_cx=100000),
    lambda d: d["modules"]["Slope"].update(n_cx=99, n_cy=99, n_r=80),
    lambda d: d["modules"]["Slope"].update(n_r=1.2),
    lambda d: d["modules"]["Slope"].update(layers=[]),
    lambda d: d["modules"]["Foundation"].update(gamma=180),
    lambda d: d["modules"]["Foundation"].update(Gk=True),
    lambda d: d["modules"]["Wall"].update(surcharge_kpa="1e999"),
    lambda d: d["modules"]["Wall"].update(B_toe=10**400),
    lambda d: d["modules"]["Sheet Pile"].update(q=float("inf")),
    lambda d: d["modules"]["Sheet Pile"].pop("gamma"),
])
def test_invalid_state_rejected_before_any_page_changes(window, state, change):
    candidate = deepcopy(state)
    candidate["metadata"]["project"] = "Must not appear"
    candidate["modules"]["Slope"]["surcharge_kpa"] = "29"
    revision = window.slope_page._revision
    change(candidate)
    with pytest.raises(ValueError):
        window.load_project_state(candidate)
    assert window.export_project_state() == state
    assert window.slope_page._revision == revision


@pytest.mark.parametrize("bad", [b'{"x":1, "x":2}', b'{"y": {"x":1,"x":2}}',
                                 b'{"bad": NaN}', b'{"q": Infinity}', b'{"x":', b'\xff',
                                 b'[' * 2400 + b']' * 2400, b' ' * (project_file.MAX_BYTES + 1)])
def test_bad_json_is_rejected(tmp_path, bad):
    path = tmp_path / "damaged.geoproj"
    path.write_bytes(bad)
    with pytest.raises(ValueError):
        project_file.read(path)


def test_quoted_brackets_in_labels_are_not_nesting(tmp_path):
    path = tmp_path / "label.geoproj"
    data = {"label": 'A "quoted" [ { ' * 20}
    path.write_text(json.dumps(data), encoding="utf-8")
    assert project_file.read(path) == data


def test_draft_saved_and_opened_without_inheriting_other_project(tmp_path, window, state, monkeypatch):
    path = tmp_path / "review.geoproj"
    window.dashboard_page.project_edit.setText("T\u00fcrkiye <site> & B")
    window.pile_page.layers.table.item(0, 3).setText("")
    window.pile_page.fields["length"].setText("12.25")
    before = window.export_project_state()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), ""))
    window.save_project_as()
    assert window._project_path == path
    assert json.loads(path.read_bytes()) == before
    window.new_project()
    window.slope_page.fields["surcharge_kpa"].setText("100")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    window.open_project()
    assert window.export_project_state() == before
    assert window.pile_page.fields["length"].text() == "12.25"
    window.load_sample_project()
    assert window._project_path is None


def test_old_project_resets_optional_fields(window, state):
    state.pop("national_annex")
    state["modules"]["Pile"].pop("model_factor")
    state["modules"]["Slope"].pop("model_floor")
    state["modules"]["Slope"].pop("surcharge_type")
    state["modules"]["Sheet Pile"].pop("overdig")
    window.slope_page.fields["model_floor"].setText("-11")
    window.pile_page.fields["model_factor"].setText("1.5")
    window.sheet_pile_page.fields["overdig"].setText("0.5")
    window.load_project_state(state)
    assert not window.pile_page.fields["model_factor"].text()
    assert not window.slope_page.fields["model_floor"].text()
    assert not window.sheet_pile_page.fields["overdig"].text()
    assert window.slope_page.choices["surcharge_type"].currentData() == "variable"


@pytest.mark.parametrize("failure", ["fsync", "replace"])
def test_interrupted_save_never_replaces_existing_file(tmp_path, state, failure, monkeypatch):
    path = tmp_path / "review.geoproj"
    project_file.save(path, state, state)
    before = path.read_bytes()
    data = deepcopy(state)
    data["metadata"]["project"] = "new name"

    def fail(*args):
        if failure == "replace":
            temp, destination = args
            assert Path(temp).parent == destination.parent == tmp_path
            assert project_file.read(temp) == data
        raise OSError("simulated interrupted save")

    with monkeypatch.context() as patch:
        patch.setattr(project_file.os, failure, fail)
        with pytest.raises(OSError, match="interrupted"):
            project_file.save(path, data, state)
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]
    project_file.save(path, data, state)
    assert project_file.read(path) == data


def test_failed_open_and_save_as_retain_path_and_title(tmp_path, window, state, monkeypatch):
    source = tmp_path / "working.geoproj"
    window._save_to(source)
    original = source.read_bytes()
    title = window.windowTitle()
    errors = []
    monkeypatch.setattr(window, "_project_error", lambda action, exc: errors.append(action))
    wrong = tmp_path / "bad.geoproj"
    wrong.write_text('{"schema":"unknown"}', encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(wrong), ""))
    window.open_project()
    assert window.export_project_state() == state
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(tmp_path / "absent" / "test.geoproj"), ""))
    window.save_project_as()
    window.wall_page.fields["gamma"].setText("NaN")
    window.save_project()
    assert errors == ["Open", "Save", "Save"]
    assert source.read_bytes() == original
    assert window._project_path == source and window.windowTitle() == title


# ── Unsaved changes ───────────────────────────────────────────────────────────

@pytest.fixture
def asked(monkeypatch):
    """Answer the question with asked.answer and count how often it came."""
    class Asked:
        answer, count = QMessageBox.Cancel, 0

    def question(*args):
        Asked.count += 1
        return Asked.answer

    monkeypatch.setattr(QMessageBox, "question", question)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: ("", ""))
    return Asked


ACTIONS = ("new_project", "load_sample_project", "open_project", "close")


@pytest.mark.parametrize("action", ACTIONS)
def test_no_question_without_changes(window, state, asked, action):
    getattr(window, action)()
    assert asked.count == 0


@pytest.mark.parametrize("change", (
    lambda w: w.wall_page.fields["H_wall"].setText("7.7"),
    lambda w: w.dashboard_page.client_edit.setText("Harbour"),
    lambda w: w.pile_page.layers.table.item(0, 3).setText("17"),
    lambda w: w._set_annex(dict(api.get_design_basis(), jurisdiction="PROJECT", name="P", edition="1", source="S")),
))
@pytest.mark.parametrize("action", ACTIONS)
def test_cancel_keeps_unsaved_changes(window, state, asked, action, change):
    window.show()
    change(window)
    before = window.export_project_state()
    getattr(window, action)()
    assert asked.count == 1 and window.isVisible() and window.export_project_state() == before
    window.hide()


def test_save_first_then_continue(window, state, asked, tmp_path, monkeypatch):
    path = tmp_path / "kept.geoproj"
    window.wall_page.fields["H_wall"].setText("7.7")
    asked.answer = QMessageBox.Save
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: ("", ""))
    window.new_project()                                   # the file window was cancelled, so nothing may be lost
    assert window.wall_page.fields["H_wall"].text() == "7.7" and window.has_unsaved_changes()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), ""))
    window.new_project()
    assert project_file.read(path)["modules"]["Wall"]["H_wall"] == "7.7"
    assert window.wall_page.fields["H_wall"].text() != "7.7" and not window.has_unsaved_changes()


def test_discard_continues_without_saving(window, state, asked):
    window.wall_page.fields["H_wall"].setText("7.7")
    asked.answer = QMessageBox.Discard
    window.new_project()
    assert asked.count == 1 and window.wall_page.fields["H_wall"].text() != "7.7"


def test_results_cannot_be_typed_over(window):
    for page in window._pages.values():
        for name in ("results_table", "slice_table", "layer_results_table"):
            if hasattr(page, name):
                assert getattr(page, name).editTriggers() == QAbstractItemView.EditTrigger.NoEditTriggers
