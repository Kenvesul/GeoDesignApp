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


def use_text(utilisation: float) -> str:
    """Load over resistance. It is infinite if no resistance is left, for example when a wall slides far."""
    return "∞" if utilisation == float("inf") else f"{utilisation:.3f}"


def settlement(analysis: dict) -> str:
    """Status of the settlement check. Without a result only a part of the settlement was calculated."""
    passes = analysis.get("sls_passes")
    return NOT_ASSESSED if passes is None else PASS if passes else FAIL
