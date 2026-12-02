"""Report from a document (design phase 6): HTML always, PDF with Edge."""

from pathlib import Path

import pytest

from doc.files import open_project
from doc.plan import PlanRequest, plan
from doc.report import export_report

EX = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture(scope="module")
def planned():
    doc = open_project(EX / "rail_long_part")
    sol, res = plan(doc, PlanRequest(preset="quick")).plans[0]
    return doc, sol, res


def test_report_html_and_pdf(planned, tmp_path):
    doc, sol, res = planned
    html, pdf, msg = export_report(doc, sol, res, tmp_path)
    text = html.read_text(encoding="utf-8")
    assert "ur20" in text and doc.get("tool").name in text
    assert f"{len(sol.assignment)} of {len(doc.get('targets').points)} points reached" in text  # summary
    from core.report import html_to_pdf  # noqa: F401 - Edge is optional

    if pdf is None:
        assert "Edge" in msg
    else:
        assert pdf.is_file() and pdf.stat().st_size > 1000


def test_report_without_point_results(planned, tmp_path):
    doc, sol, _ = planned
    html, _pdf, _msg = export_report(doc, sol, None, tmp_path, pdf=False)
    assert "re-run" in html.read_text(encoding="utf-8").lower()
