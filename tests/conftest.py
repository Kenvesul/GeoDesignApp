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
