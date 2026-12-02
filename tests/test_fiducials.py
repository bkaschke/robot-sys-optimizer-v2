"""Fiducial markers at mobile stations (design 7.8): 1:1 PDFs, floor layout, poses CSV."""

import re
from pathlib import Path

import pytest

from doc.extras import MarkerSettings
from doc.fiducials import decode, export_markers, layout_svg, markers, poses_csv, render_pages
from doc.files import open_project
from doc.plan import PlanRequest, plan

EX = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture(scope="module")
def planned():
    doc = open_project(EX / "mobile_amr")
    sol, _res = plan(doc, PlanRequest(preset="quick")).plans[0]
    return doc, sol


@pytest.mark.parametrize("kind", ["apriltag_36h11", "aruco_4x4_50"])
def test_page_decodes_at_size(planned, kind, tmp_path):
    doc, sol = planned
    s = MarkerSettings(kind=kind, size_mm=120, first_id=5)
    ms = markers(doc, sol, s)
    assert [m.id for m in ms] == list(range(5, 5 + len(sol.stations)))
    dpi = 150
    png = tmp_path / "p.png"
    render_pages(s, ms[1:2], [tmp_path / "p.pdf"], [png], dpi=dpi)
    from PIL import Image

    assert Image.open(png).size == (round(210 / 25.4 * dpi), round(297 / 25.4 * dpi))  # A4 portrait
    found = decode(kind, png)
    assert found["ids"] == [ms[1].id]
    assert found["edges_px"][0] == pytest.approx(120 / 25.4 * dpi, abs=2)


def test_exports(planned, tmp_path):
    doc, sol = planned
    s = MarkerSettings(size_mm=100)
    files = export_markers(doc, sol, s, tmp_path)
    pdfs = [f for f in files if f.suffix == ".pdf"]
    assert len(pdfs) == len(sol.stations)
    box = re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)", pdfs[0].read_bytes())
    assert (
        box
        and float(box.group(1)) == pytest.approx(595.3, abs=1)
        and float(box.group(2)) == pytest.approx(841.9, abs=1)
    )
    ms = markers(doc, sol, s)
    csv = poses_csv(doc, ms).strip().splitlines()
    assert csv[0].startswith("id,station,") and len(csv) == len(ms) + 1
    svg = layout_svg(doc, sol, ms)
    assert all(f"S{k + 1}" in svg for k in range(len(sol.stations)))


def test_too_many_stations(planned):
    doc, sol = planned
    with pytest.raises(ValueError, match="apriltag_16h5"):
        markers(doc, sol, MarkerSettings(kind="apriltag_16h5", first_id=29))
