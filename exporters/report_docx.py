"""Word calculation sheets that can be edited. exporters/report_content.py decides what they say."""
from datetime import date

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from core.design_basis import AI_LABEL
from exporters import report_content as content
from exporters import verdict
from exporters.figure import png
from exporters.text import printable

_NAVY, _WHITE, _LIGHT_BLUE, _GREY = "1A3A5C", "FFFFFF", "D6E8F7", "EEEEEE"
_WIDTH = 17.0       # cm between the margins
_CENTRE, _RIGHT = WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.RIGHT


def _element(name, **attributes):
    """OOXML element for the settings that python-docx does not offer."""
    element = OxmlElement(f"w:{name}")
    for key, value in attributes.items():
        element.set(qn(f"w:{key}"), str(value))
    return element


def _write_text(paragraph, text, size, colour=None, bold=False, italic=False, align=None):
    run = paragraph.add_run(printable(text))
    run.bold, run.italic, run.font.size = bold, italic, Pt(size)
    if colour:
        run.font.color.rgb = RGBColor.from_string(colour.lstrip("#"))
    if align is not None:
        paragraph.alignment = align


def _write_cell(cell, text, fill=_WHITE, size=9, **look):
    cell._tc.get_or_add_tcPr().append(_element("shd", val="clear", color="auto", fill=fill))
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_before = paragraph.paragraph_format.space_after = Pt(1)
    _write_text(paragraph, text, size, **look)


def _add_table(document, widths, rows):
    """Empty grid with column widths as shares of the text width."""
    table = document.add_table(rows=rows, cols=len(widths))
    table.style, table.alignment, table.autofit = "Table Grid", WD_TABLE_ALIGNMENT.LEFT, False
    for column, share in zip(table.columns, widths):
        column.width = Cm(_WIDTH * share)
        for cell in column.cells:
            cell.width = Cm(_WIDTH * share)
    return table


def _heading(document, title, project="Untitled Project", job_ref="—", calc_by="—", checked_by="—", client=""):
    """Project and job at the top of the document."""
    rows = [("GeoDesignApp: " + title, f"Project: {project}"),
            ("Eurocode 7  EN 1997-1:2004  ·  Design Approach 1", f"Job Ref: {job_ref}"),
            (f"Date: {date.today().strftime('%d %b %Y')}", f"Calc: {calc_by}   Chk: {checked_by}")]
    if client:
        rows.append((f"Client / Site: {client}", ""))
    table = _add_table(document, (.5, .5), len(rows))
    for number, (row, (left, right)) in enumerate(zip(table.rows, rows)):
        first = number == 0
        look = dict(fill=_NAVY if first else _LIGHT_BLUE, colour=_WHITE if first else None, bold=first)
        _write_cell(row.cells[0], left, size=11 if first else 9, **look)
        _write_cell(row.cells[1], right, align=_RIGHT, **look)


def _add_heading(document, block):
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_before, paragraph.paragraph_format.space_after = Pt(10), Pt(4)
    paragraph.paragraph_format.keep_with_next = True
    _write_text(paragraph, block.text, 11, _NAVY, bold=True)
    border = _element("pBdr")
    border.append(_element("bottom", val="single", sz=6, space=1, color=_NAVY))
    paragraph._p.get_or_add_pPr().append(border)


def _add_text(document, block):
    document.add_paragraph(printable(block.text))


def _add_content_table(document, block):
    table = _add_table(document, block.widths, len(block.rows))
    for number, (row, values) in enumerate(zip(table.rows, block.rows)):
        for cell, value in zip(row.cells, values):
            if isinstance(value, content.Check):
                look = dict(colour=verdict.COLOUR[value.status], bold=True)
                value = value.text
            else:
                look = dict(colour=None if number else _WHITE, bold=not number)
            _write_cell(cell, value, size=8.5, fill=(_WHITE if number % 2 else _GREY) if number else _NAVY, **look)
    document.add_paragraph()


def _add_stamp(document, block):
    status = verdict.result_status(block.analysis)
    _write_text(document.add_paragraph(), block.prefix + verdict.SENTENCE[status], 14, verdict.COLOUR[status], bold=True, align=_CENTRE)
    for line in block.lines:
        document.add_paragraph(printable(line))


_ADD = {content.Heading: _add_heading, content.Text: _add_text, content.Table: _add_content_table, content.Stamp: _add_stamp}


def write_report(path, analysis: dict, **header) -> None:
    """Calculation sheet for one result. header: project, job_ref, calc_by, checked_by, client."""
    document = Document()
    style, page = document.styles["Normal"], document.sections[0]
    style.font.name, style.font.size = "Arial", Pt(10)
    style.paragraph_format.space_before, style.paragraph_format.space_after = Pt(0), Pt(4)
    page.page_width, page.page_height = Cm(21.0), Cm(29.7)
    page.left_margin = page.right_margin = page.top_margin = page.bottom_margin = Cm(2.0)
    _write_text(page.header.paragraphs[0], AI_LABEL, 8.5, verdict.COLOUR[verdict.FAIL], bold=True, align=_CENTRE)

    _heading(document, content.title(analysis), **header)
    for block in content.blocks(analysis):
        if isinstance(block, content.Picture):
            try:
                document.add_picture(png(block.draw(analysis), 140), width=Cm(_WIDTH))
            except Exception as exc:        # the numbers are still worth printing, but the gap must show
                document.add_paragraph(printable(f"Drawing not available: {exc}"))
        else:
            _ADD[type(block)](document, block)
    _write_text(document.add_paragraph(), "Generated by GeoDesignApp · Eurocode 7 EN 1997-1:2004 · Results are characteristic "
                "unless noted. Verify all inputs before using for design.", 7, italic=True, align=_CENTRE)
    document.save(str(path))
