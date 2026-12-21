"""Exercise the installed desktop and exports without user files or network access."""
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from pypdf import PdfReader

import api
from desktop import project_file


def verify(window):
    if not api.get_soil_library() or not api.get_ec7_factors():
        raise RuntimeError("Packaged reference data missing.")
    with TemporaryDirectory(prefix="geodesign-check-") as folder:
        project = Path(folder) / "sample.geoproj"
        window.load_sample_project()
        state = window.export_project_state()
        project_file.save(project, state, window._project_template)
        window.new_project()
        window.load_project_state(project_file.read(project))
        if window.export_project_state() != state:
            raise RuntimeError("Packaged project did not round-trip.")

        analyses = []
        for name, page in window._pages.items():
            result = page._run_request(page._build_payload())
            if not result.get("ok") or not result.get("plot_png"):
                raise RuntimeError(f"{name} analysis or plot failed: {result.get('error')}")
            page._on_result(result)
            analyses.append(page.last_result)
        pdf = Path(folder) / "sample.pdf"
        word = Path(folder) / "slope.docx"
        api.export_project_pdf(analyses, str(pdf))
        api.export_docx(window.slope_page.last_result, str(word))
        text = " ".join(page.extract_text() for page in PdfReader(pdf).pages)
        if text.count("Calculation basis and checks") != 5 or "Render Error" in text:
            raise RuntimeError("Packaged project report lost a section.")
        if not any("Calculation basis and checks" in p.text for p in Document(word).paragraphs):
            raise RuntimeError("Packaged Word report missing calculation basis.")
