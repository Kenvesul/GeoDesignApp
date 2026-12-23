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


def settlement(analysis: dict) -> dict:
    """The settlement check as its own small result; None means only partly calculated."""
    passes = analysis.get("sls_passes")
    return {"passes": passes, "not_assessed": passes is None}


def slope_stamp(verification) -> tuple[dict, str, list[str]]:
    """Result to stamp, words in front of it and the lines below it, for both slope reports.

    With a full analysis the stamp covers every check that was run. A bare DA1 verification has only its own result.
    """
    scope = f"DA1 {getattr(verification, 'surfaces', 'circular')} check only"
    numbers = (f"Governing: {verification.governing.label}, FoS_d = {verification.fos_d_min:.4f} "
               f"(FoS_char = {verification.fos_char:.4f})")
    overall = getattr(verification, "overall", None)
    if overall is None:
        return {"passes": verification.passes}, f"{scope}: ", [numbers]
    met = "both combinations met" if verification.passes else "not met"
    lines = [f"{scope}: {met}. {numbers}"]
    return overall, "All checks run: ", [f"Not met: {check}" for check in verification.not_met] + lines


def sentence(analysis: dict) -> str:
    """Verdict line for reports."""
    return SENTENCE[result_status(analysis)]
