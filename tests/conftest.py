"""Shared test setup."""
import pytest


@pytest.fixture(scope="session", autouse=True)
def nobody_can_answer_questions():
    """A question about unsaved changes would stop the tests for ever. Tests of the question replace this answer."""
    try:
        from PySide6.QtWidgets import QMessageBox
    except ImportError:
        yield
        return
    original = QMessageBox.question
    QMessageBox.question = staticmethod(lambda *args, **kwargs: QMessageBox.StandardButton.Discard)
    yield
    QMessageBox.question = original


@pytest.fixture(scope="session", autouse=True)
def settings_file(tmp_path_factory):
    """The window saves its settings in the home folder. The tests use a temporary file, never the one of the user."""
    try:
        from desktop import main_window
    except ImportError:
        yield None
        return
    original = main_window._prefs_path
    path = tmp_path_factory.mktemp("settings") / "prefs.json"
    main_window._prefs_path = lambda: path
    yield path
    main_window._prefs_path = original
