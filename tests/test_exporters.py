"""Drawings, PDF and Word reports of all five analyses, checked by opening the finished files."""
import io
import zipfile

from docx import Document
from matplotlib.figure import Figure
from pypdf import PdfReader
import pytest

import api
from exporters.plot_bishop import plot_fos_heatmap
from exporters.plot_foundation import plot_foundation_bearing
from exporters.plot_pile import plot_pile_capacity
from exporters.plot_sheet_pile import plot_sheet_pile
from exporters.plot_slope import plot_slope_stability
from exporters.plot_wall import plot_retaining_wall
from exporters.verdict import SENTENCE

SAND = dict(soil_name="Dense Sand", gamma=19.0, phi_k=35.0, c_k=0.0)
FOOTING = dict(SAND, B=2.0, L=3.0, Df=1.0, Gk=400.0, Qk=150.0)
WALL = dict(SAND, gamma=18.0, phi_k=30.0, H_wall=4.0, B_base=2.8, B_toe=0.5, t_stem_base=0.4, t_stem_top=0.3, t_base=0.45)
CASES = {
    "slope": dict(SAND, slope_points=[(0, 3), (6, 3), (12, 0), (18, 0)], n_cx=8, n_cy=8, n_r=6),
    "foundation": FOOTING,
    "footing that fails": dict(FOOTING, B=0.5, Gk=5000.0, Qk=2000.0),
    "wall": WALL,
    "wall that fails": dict(WALL, B_base=1.8, B_toe=0.3, t_stem_base=0.3, t_stem_top=0.2, t_base=0.3),
    "pile": dict(diameter=0.6, length=12, Gk=600, Qk=100, layers=[
        dict(label="Dense Sand", thickness=12, gamma=19, phi_k=35, soil_type="sand")]),
    "sheet_pile": dict(h_retained=5, phi_k=35, gamma=19, label="Dense Sand"),
}
DRAW = dict(slope=plot_slope_stability, foundation=plot_foundation_bearing, wall=plot_retaining_wall, pile=plot_pile_capacity,
            sheet_pile=plot_sheet_pile)
HEADER = dict(project="Trial Project", job_ref="REF-007", calc_by="Auto", checked_by="QA")


@pytest.fixture(scope="module")
def results():
    kinds = {"footing that fails": "foundation", "wall that fails": "wall"}
    found = {name: getattr(api, f"run_{kinds.get(name, name)}_analysis")(params) for name, params in CASES.items()}
    assert all(result["ok"] for result in found.values())
    assert found["footing that fails"]["passes"] is found["wall that fails"]["passes"] is False
    return found


@pytest.mark.parametrize("name", CASES)
def test_drawing(results, name):
    result = results[name]
    draw = DRAW[result["analysis_type"]]
    figure = draw(result)
    assert isinstance(figure, Figure)
    for axes in figure.axes:
        assert axes.get_xlabel() and (axes.get_ylabel() or axes is not figure.axes[0])
        assert axes.get_xlim()[0] != axes.get_xlim()[1] and axes.get_ylim()[0] != axes.get_ylim()[1]
        assert axes.texts
    titled = draw(result, title="My title")
    assert "My title" in (titled.get_suptitle() or titled.axes[0].get_title())
    picture = api.export_plot_png(result, dpi=150)
    assert picture.startswith(b"\x89PNG\r\n\x1a\n") and len(picture) >= 50_000


def test_heatmap_has_a_colour_bar(results):
    assert len(plot_fos_heatmap(results["slope"]).axes) == 2
    picture = api.export_heatmap_png(results["slope"], dpi=96)
    assert picture.startswith(b"\x89PNG") and len(picture) > 20_000


def test_footing_drawing_gives_the_width(results):
    assert any("B = 2.00" in text.get_text() for text in plot_foundation_bearing(results["foundation"]).axes[0].texts)


def test_wall_drawing_covers_the_wall_and_gives_the_pressure(results):
    """The thrust acts down to the underside of the base, so the largest pressure is Ka gamma (H + t_base)."""
    axes = plot_retaining_wall(results["wall"]).axes[0]
    low, high = axes.get_ylim()
    assert low < 0 and high >= WALL["H_wall"]
    pressure = results["wall"]["Ka"] * WALL["gamma"] * (WALL["H_wall"] + WALL["t_base"])
    assert any(f"{pressure:.1f}" in text.get_text() for text in axes.texts)


@pytest.mark.parametrize("name", CASES)
def test_reports(tmp_path, results, name):
    result = results[name]
    pdf, word = str(tmp_path / "a.pdf"), str(tmp_path / "a.docx")
    assert api.export_pdf(result, pdf, **HEADER) == pdf and api.export_docx(result, word, **HEADER) == word

    pages = PdfReader(pdf).pages
    document = Document(word)
    printed = " ".join(" ".join(page.extract_text() for page in pages).split())
    cells = [cell.text for table in document.tables for row in table.rows for cell in row.cells]
    written = " ".join(" ".join([*(paragraph.text for paragraph in document.paragraphs), *cells]).split())
    for text in (printed, written):
        for part in ("Trial Project", "REF-007", "DA1", "EC7", "Dense Sand", SENTENCE[result["status"]],
                     "Calculation basis and checks"):
            assert part in text, part
    assert len(document.tables) >= 3                                # heading, inputs, checks
    drawn = result["analysis_type"] in ("slope", "pile", "sheet_pile")
    with zipfile.ZipFile(word) as file:
        assert drawn == any(entry.startswith("word/media/") for entry in file.namelist())
    assert drawn == any(page.images for page in pages)


def test_both_reports_say_the_same(tmp_path, results):
    """They had two separate texts, and each missed something that the other one showed."""
    for name, result in results.items():
        api.export_pdf(result, str(tmp_path / "a.pdf"))
        api.export_docx(result, str(tmp_path / "a.docx"))
        document = Document(tmp_path / "a.docx")
        printed = "".join("".join(page.extract_text() for page in PdfReader(tmp_path / "a.pdf").pages).split())
        texts = [p.text for p in document.paragraphs[:-1]]          # the last one is the note about the program
        texts += [cell.text for table in document.tables[1:] for row in table.rows for cell in row.cells]
        for text in texts:
            # A page break can cut a text, so compare words.
            assert all(word in printed for word in text.split()), (name, text)


def test_project_report(tmp_path, results):
    one, all_of_them = tmp_path / "one.pdf", tmp_path / "all.pdf"
    api.export_project_pdf([results["foundation"]], str(one), **HEADER)
    assert api.export_project_pdf(list(results.values()), str(all_of_them), **HEADER) == str(all_of_them)
    assert one.read_bytes().startswith(b"%PDF") and len(PdfReader(one).pages) >= 2
    pages = PdfReader(all_of_them).pages
    assert len(pages) >= 1 + len(results)
    assert f"Analyses: {len(results)}" in " ".join(pages[0].extract_text().split())


def test_cover_shows_the_number_closest_to_its_limit(tmp_path, results):
    """It always showed Combination 2, so a part could be marked FAIL beside a number that passes."""
    wall = api.run_wall_analysis(dict(gamma=19, phi_k=26, H_wall=2.0, B_base=1.3, B_toe=0.2, t_stem_base=0.3, t_stem_top=0.3,
                                      t_base=0.4, surcharge_kpa=10, cover_front=0.5))
    worst = wall["comb1"]["bearing"]["utilisation"]
    assert worst > wall["comb2"]["bearing"]["utilisation"]
    api.export_project_pdf([wall], str(tmp_path / "a.pdf"))
    assert f"Bearing η = {worst:.3f}" in " ".join(PdfReader(tmp_path / "a.pdf").pages[0].extract_text().split())


def test_wall_without_contact_below_the_base_is_refused():
    result = api.run_wall_analysis(dict(CASES["wall that fails"], B_base=1.2))
    assert not result["ok"] and "base contact" in result["errors"][0]


def test_pictures_in_word_can_be_opened(tmp_path, results):
    from matplotlib.image import imread
    api.export_docx(results["pile"], str(tmp_path / "a.docx"))
    with zipfile.ZipFile(tmp_path / "a.docx") as file:
        name = next(entry for entry in file.namelist() if entry.startswith("word/media/"))
        assert imread(io.BytesIO(file.read(name))).std() > 0.01
