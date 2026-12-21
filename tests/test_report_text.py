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
