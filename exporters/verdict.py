"""One wording and colour per result status, shared by the plots and both report formats."""

from core.guards import FAIL, NOT_ASSESSED, PASS, result_status

COLOUR = {PASS: "#1D6A2B", FAIL: "#B91C1C", NOT_ASSESSED: "#B45309"}
BACKGROUND = {PASS: "#EAF7EA", FAIL: "#FDECEA", NOT_ASSESSED: "#FEF3C7"}
SENTENCE = {
    PASS: "SATISFACTORY — PASS",
    FAIL: "UNSATISFACTORY — FAIL",
    NOT_ASSESSED: "NOT ASSESSED — see notes",
}
MARK = {PASS: "PASS ✓", FAIL: "FAIL ✗", NOT_ASSESSED: "NOT ASSESSED"}


def colour(analysis: dict) -> str:
    return COLOUR[result_status(analysis)]


def mark(analysis: dict) -> str:
    """Short label for plots and tables."""
    return MARK[result_status(analysis)]


def settlement(analysis: dict) -> dict:
    """The settlement check as its own small result; None means only partly calculated."""
    passes = analysis.get("sls_passes")
    return {"passes": passes, "not_assessed": passes is None}


def sentence(analysis: dict) -> str:
    """Verdict line for reports."""
    return SENTENCE[result_status(analysis)]
