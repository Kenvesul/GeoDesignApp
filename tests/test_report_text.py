"""ReportLab must display user text literally, not treat it as formatting."""
from docx import Document
from pypdf import PdfReader
import pytest

import api


def test_plain_text_in_all_reports_and_cover(tmp_path):
    name = "<b>Site</b> & A"
    label = "<i>Sand</i>"
    soil = dict(soil_name=label, gamma=18, phi_k=30, c_k=0)
    results = [
        api.run_slope_analysis(dict(soil, slope_points=[[0, 0], [6, 0], [12, 3], [18, 3]])),
        api.run_foundation_analysis(dict(soil, B=2, L=3, Df=1, Gk=300)),
        api.run_wall_analysis(dict(soil, H_wall=4, B_base=4.5, B_toe=1)),
        api.run_pile_analysis(dict(pile_type="driven", diameter=.6, length=15, Gk=800, model_factor=1.25,
                                   layers=[dict(thickness=15, gamma=20, soil_type="sand",
                                                phi_k=35, c_k=0, label=label)])),
        api.run_sheet_pile_analysis(dict(h_retained=6, phi_k=32, gamma=19, q=10, label=label)),
    ]
    for result in results:
        assert result["ok"], result.get("error")
        result["warnings"].append("Review <u>note</u> & 1 < 2")
    path = tmp_path / "combined.pdf"
    api.export_project_pdf(results, str(path), project=name, job_ref="REF <x>",
                           calc_by="A&B", checked_by="<b>QA</b>")
    pages = PdfReader(path).pages
    text = " ".join(" ".join(page.extract_text() for page in pages).split())
    assert text.count(name) == 6
    assert text.count("Review <u>note</u> & 1 < 2") == 5
    assert text.count(label) >= 3
    assert text.count("REF <x>") == 6
    assert text.count("A&B") == 6 and text.count("<b>QA</b>") == 6
    assert "Render Error" not in text and "&amp;" not in text
    assert len(pages) > 6 and all(api.AI_LABEL in page.extract_text() for page in pages)


@pytest.mark.parametrize("kind,params", [
    ("", dict(slope_points=[[0, 0], [6, 0], [12, 3], [18, 3]], gamma=18, phi_k=30, c_k=0)),
    ("foundation_", dict(gamma=18, phi_k=30, c_k=0, B=2, L=3, Df=1, Gk=300)),
    ("wall_", dict(gamma=18, phi_k=30, c_k=0, H_wall=4, B_base=4.5, B_toe=1)),
    ("pile_", dict(pile_type="driven", diameter=.6, length=15, Gk=800,
                   layers=[dict(thickness=15, gamma=20, soil_type="sand", phi_k=35, c_k=0)])),
    ("sheet_pile_", dict(h_retained=6, phi_k=32, gamma=19, q=10)),
])
def test_ai_label_is_on_every_page(tmp_path, kind, params):
    result = getattr(api, f"run_{kind or 'slope_'}analysis")(params)
    assert result["ok"], result.get("error")
    getattr(api, f"export_{kind}pdf")(result, str(tmp_path / "a.pdf"))
    assert all(api.AI_LABEL in page.extract_text() for page in PdfReader(tmp_path / "a.pdf").pages)
    getattr(api, f"export_{kind}docx")(result, str(tmp_path / "a.docx"))
    assert [p.text for p in Document(tmp_path / "a.docx").sections[0].header.paragraphs] == [api.AI_LABEL]


RUNS = {
    "": dict(slope_points=[[0, 0], [6, 0], [12, 3], [18, 3]], gamma=18, phi_k=30, c_k=0),
    "foundation_": dict(gamma=18, phi_k=30, c_k=0, B=2, L=3, Df=1, Gk=300),
    "wall_": dict(gamma=18, phi_k=30, c_k=0, H_wall=4, B_base=4.5, B_toe=1),
    "pile_": dict(pile_type="driven", diameter=.6, length=15, Gk=800,
                  layers=[dict(thickness=15, gamma=20, soil_type="sand", phi_k=35, c_k=0)]),
    "sheet_pile_": dict(h_retained=6, phi_k=32, gamma=19, q=10),
}


@pytest.mark.parametrize("kind", RUNS)
def test_client_and_control_characters_in_every_report(tmp_path, kind):
    """A vertical tab from a spreadsheet stopped the Word export. The client was never printed."""
    result = getattr(api, f"run_{kind or 'slope_'}analysis")(RUNS[kind])
    result.setdefault("warnings", []).append("Note\x0bwith\x00tab")
    title = dict(project="Site\x0bA", job_ref="R\x0c1", client="Harbour\x0b& Port", calc_by="A\x01", checked_by="B")
    word, pdf = str(tmp_path / "a.docx"), str(tmp_path / "a.pdf")
    getattr(api, f"export_{kind}docx")(result, word, **title)
    document = Document(word)
    cells = [cell.text for table in document.tables for row in table.rows for cell in row.cells]
    assert "Client / Site: Harbour & Port" in cells and "Project: Site A" in cells
    getattr(api, f"export_{kind}pdf")(result, pdf, **title)
    assert "Client / Site: Harbour & Port" in " ".join(PdfReader(pdf).pages[0].extract_text().split())
    getattr(api, f"export_{kind}docx")(result, word)
    assert "Client" not in " ".join(cell.text for row in Document(word).tables[0].rows for cell in row.cells)
    api.export_project_pdf([result], pdf, **title)
    text = [" ".join(page.extract_text().split()) for page in PdfReader(pdf).pages]
    assert all("Harbour & Port" in page for page in text[:2])


def test_pictures_keep_their_proportions():
    import matplotlib.pyplot as plt
    from exporters import report_pdf
    for size in ((8, 2), (6, 4), (4, 12)):
        picture = report_pdf._figure(plt.figure(figsize=size), 100)
        assert picture.drawWidth / picture.drawHeight == pytest.approx(picture.imageWidth / picture.imageHeight)
        assert picture.drawWidth <= report_pdf.INNER_W + .01 and picture.drawHeight <= .6*report_pdf.PAGE_H + .01


def test_pdf_shows_pass_and_fail_in_colour():
    from exporters import report_pdf, verdict
    styles = report_pdf._styles()
    for passes, status in ((True, verdict.PASS), (False, verdict.FAIL)):
        cell = report_pdf._result(passes, styles)
        assert cell.text == status and "#" + cell.style.textColor.hexval()[2:].upper() == verdict.COLOUR[status]


def test_settlement_result_is_red_in_the_pdf(tmp_path):
    result = api.run_foundation_analysis(dict(gamma=18, phi_k=0, c_k=60, B=2.5, L=2.5, Df=1, Gk=400, Qk=100, Cc=.25,
                                              Cs=.05, e0=.85, sigma_v0=60, H_layer=4, cv=1))
    assert result["ok"] and result["uls_passes"] and result["sls_passes"] is False and result["t_95_years"]
    api.export_foundation_pdf(result, str(tmp_path / "a.pdf"))
    colours, seen = [], {}

    def operator(op, args, cm, tm):
        if op == b"rg":
            colours.append(tuple(round(255*float(v)) for v in args))

    def text(value, cm, tm, font, size):
        seen.setdefault(value.strip(), []).append(colours[-1] if colours else None)

    PdfReader(tmp_path / "a.pdf").pages[0].extract_text(visitor_operand_before=operator, visitor_text=text)
    assert seen["FAIL"] == [(0xB9, 0x1C, 0x1C)]
    assert seen[f"{result['t_95_years']:.1f} years"] == [(0, 0, 0)]
