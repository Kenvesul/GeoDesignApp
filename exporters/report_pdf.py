"""PDF calculation sheets. exporters/report_content.py decides what they say."""
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.design_basis import AI_LABEL
from exporters import report_content as content
from exporters import verdict
from exporters.figure import png
from exporters.text import printable

PAGE_W, PAGE_H = A4
MARGIN = 20 * mm
INNER_W = PAGE_W - 2 * MARGIN

_DARK_BLUE = colors.HexColor("#1A3A5C")
_MID_BLUE = colors.HexColor("#2E6DA4")
_LIGHT_BLUE = colors.HexColor("#D6E8F7")
_GREY = colors.HexColor("#EEEEEE")

# Matplotlib already distributes these fonts. Helvetica loses Greek symbols and Turkish letters.
_FONT_PATH = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
for _name in ("DejaVuSans", "DejaVuSans-Bold"):
    pdfmetrics.registerFont(TTFont(_name, str(_FONT_PATH / f"{_name}.ttf")))
pdfmetrics.registerFontFamily("DejaVuSans", normal="DejaVuSans", bold="DejaVuSans-Bold")


def _style(name, size, leading, bold=False, **options):
    return ParagraphStyle(name, fontName="DejaVuSans-Bold" if bold else "DejaVuSans", fontSize=size, leading=leading, **options)


_TITLE = _style("title", 13, 16, True, textColor=_DARK_BLUE, spaceAfter=2)
_SUBTITLE = _style("subtitle", 9, 12, textColor=_MID_BLUE, spaceAfter=6)
_PROJECT = _style("project", 13, 16, True, textColor=_MID_BLUE)
_H2 = _style("h2", 10, 12, True, textColor=_DARK_BLUE, spaceBefore=8, spaceAfter=3, keepWithNext=1)
_BODY = _style("body", 8, 11, spaceAfter=2)
_CELL = _style("cell", 7.5, 9)
_BOLD = _style("bold", 7.5, 9, True)
_VERDICT = _style("verdict", 13, 18, True, alignment=TA_CENTER)


def _plain(value, style):
    """Use one plain-text boundary for ReportLab's markup-aware paragraph parser."""
    return Paragraph(escape(printable(value)), style)


def _coloured(text, status, style):
    """Text in the colour of the result. A TEXTCOLOR in a table style does not reach a paragraph."""
    return _plain(text, ParagraphStyle(status, parent=style, textColor=colors.HexColor(verdict.COLOUR[status])))


def _cell(value, bold=False):
    if isinstance(value, content.Check):
        return _coloured(value.text, value.status, _BOLD)
    return _plain(value, _BOLD if bold else _CELL)


def _table(table: content.Table):
    head, *rows = table.rows
    cells = [[_cell(value, True) for value in head],
             *([_cell(value, column == 0) for column, value in enumerate(row)] for row in rows)]
    drawn = Table(cells, colWidths=[INNER_W * share for share in table.widths], repeatRows=1, spaceBefore=2, spaceAfter=4*mm)
    drawn.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), _LIGHT_BLUE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _GREY]),
        ("BOX", (0, 0), (-1, -1), 0.5, _DARK_BLUE),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return drawn


def _stamp(stamp: content.Stamp):
    status = verdict.result_status(stamp.analysis)
    rows = [[_coloured(stamp.prefix + verdict.SENTENCE[status], status, _VERDICT)], *([_plain(line, _BODY)] for line in stamp.lines)]
    drawn = Table(rows, colWidths=[INNER_W], spaceAfter=3*mm)
    drawn.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(verdict.BACKGROUND[status])),
        ("BOX", (0, 0), (-1, -1), 1.5, colors.HexColor(verdict.COLOUR[status])),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return drawn


def _figure(figure, dpi=140):
    """Matplotlib figure at the largest size that fits the page. Height and width keep the same scale."""
    picture = Image(png(figure, dpi))
    scale = min(INNER_W / picture.imageWidth, 0.6 * PAGE_H / picture.imageHeight)
    picture.drawWidth, picture.drawHeight = scale * picture.imageWidth, scale * picture.imageHeight
    return picture


def _today() -> str:
    return date.today().strftime("%d %b %Y")


def _heading(title, project="Untitled Project", job_ref="—", calc_by="—", checked_by="—", client=""):
    """Project and job at the top of each calculation sheet."""
    rows = [[_plain("GeoDesignApp: " + title, _TITLE), _plain(f"Ref: {job_ref}", _BODY), _plain(f"Date: {_today()}", _BODY)],
            [_plain(f"Project: {project}", _SUBTITLE), _plain(f"Calc by: {calc_by}", _BODY),
             _plain(f"Checked: {checked_by}", _BODY)]]
    if client:
        rows.append([_plain(f"Client / Site: {client}", _BODY), "", ""])
    drawn = Table(rows, colWidths=[INNER_W * 0.55, INNER_W * 0.25, INNER_W * 0.20], spaceAfter=4*mm)
    drawn.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), _LIGHT_BLUE),
        *([("SPAN", (0, 2), (-1, 2))] if client else []),
        ("BOX", (0, 0), (-1, -1), 0.5, _DARK_BLUE),
        ("GRID", (0, 0), (-1, -1), 0.3, _MID_BLUE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return drawn


def _sheet(analysis, header) -> list:
    """One calculation sheet as ReportLab parts."""
    parts = [_heading(content.title(analysis), **header)]
    for block in content.blocks(analysis):
        if isinstance(block, content.Picture):
            try:
                parts += [_figure(block.draw(analysis)), Spacer(1, 3*mm)]
            except Exception as exc:        # the numbers are still worth printing, but the gap must show
                parts.append(_plain(f"Drawing not available: {exc}", _BODY))
        else:
            parts.append({content.Heading: lambda b: _plain(b.text, _H2), content.Text: lambda b: _plain(b.text, _BODY),
                          content.Table: _table, content.Stamp: _stamp}[type(block)](block))
    return parts


def _page(canvas, doc):
    """Warning at the top and number at the bottom of every page."""
    canvas.saveState()
    canvas.setFont("Helvetica-Bold", 8.5)
    canvas.setFillColor(colors.HexColor(verdict.COLOUR[verdict.FAIL]))
    canvas.drawCentredString(PAGE_W/2, PAGE_H - 11*mm, AI_LABEL)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.black)
    canvas.drawCentredString(PAGE_W/2, 11*mm, f"Page {canvas.getPageNumber()}")
    canvas.restoreState()


def _write(path, parts, project):
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=MARGIN,
                      title=printable(project)).build(parts, onFirstPage=_page, onLaterPages=_page)


def write_report(path, analysis: dict, **header) -> None:
    """Calculation sheet for one result. header: project, job_ref, calc_by, checked_by, client."""
    _write(path, _sheet(analysis, header), header.get("project", ""))


def write_project_report(path, analyses: list, **header) -> None:
    """Cover with a summary, then one calculation sheet per result. Nothing is written if a sheet fails."""
    project = header.get("project") or "Untitled Project"
    summary, sheets = [], []
    for number, analysis in enumerate(analyses, 1):
        name = content.title(analysis)
        status = verdict.result_status(analysis)
        result = "See separate checks" if analysis["analysis_type"] == "slope" and status == verdict.PASS else \
            content.Check(status, status)
        try:
            summary.append((str(number), name, content.key_result(analysis), result))
            sheets += [PageBreak(), *_sheet(analysis, header)]
        except Exception as exc:
            raise ValueError(f'The part "{name}" could not be written, so no report was saved. '
                             f"Run that analysis again. ({type(exc).__name__}: {exc})") from exc
    parts = [
        Spacer(1, 20*mm), _plain("GEOTECHNICAL CALCULATION REPORT", _TITLE), HRFlowable(width=INNER_W, thickness=2, color=_DARK_BLUE),
        Spacer(1, 8*mm), _plain(project, _PROJECT), Spacer(1, 4*mm),
        _table(content.Table((.3, .7), [
            ("Job reference:", header.get("job_ref") or "—"), ("Client / Site:", header.get("client") or "—"), ("Date:", _today()),
            ("Prepared by:", header.get("calc_by") or "—"), ("Checked by:", header.get("checked_by") or "—"),
            ("Analyses:", str(len(analyses)))])),
        _plain("Analysis Summary", _H2),
        _table(content.Table((.06, .36, .34, .24), [("#", "Analysis Type", "Key Result", "Status"), *summary])),
        _plain("Numerical checks only, not design approval. Review the recorded basis, factors and warnings "
               "in each section. A project factor set does not certify national compliance. "
               "A slope seismic screen is not a TBDY 2018 approval.", _BODY),
    ]
    _write(path, parts + sheets, project)
