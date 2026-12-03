"""Quote workspace (design 7.2, phase 6 'done when'): a beginner path from a part to a PDF."""

from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.gui
ROOT = Path(__file__).resolve().parents[1]
MANDRELS = ROOT / "assets" / "parts" / "mandrels"


@pytest.fixture
def win(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    yield w
    w.undo_stack.setClean()
    w.close()


def test_example_to_report(win, tmp_path):
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    q = win.quote
    assert not q.states()["run"].done
    assert q.run(block=True)
    out = q.export(tmp_path)
    assert out is not None and out.is_file()
    assert all(s.done for s in q.states().values() if not s.optional)
    assert "✓" in q.rows["report"][0].text()


def test_metrics_and_paths_step(win, tmp_path):
    """Review round 2026-12-02: the quote's numbers after a plan; Paths (default settings) gives a
    simulated cycle time, said so in the panel and the report."""
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    q = win.quote
    assert not q.metrics.isVisibleTo(win)
    assert q.run(block=True)
    assert q.metrics.isVisibleTo(win)
    text = q.metrics.text()
    assert "Stops" in text and "%" in text and "estimated" in text.lower()
    assert q.build_paths(block=True)
    assert "simulated" in q.metrics.text()
    assert "✓" in q.rows["paths"][0].text()
    out = q.export(tmp_path)
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert out is not None and "simulated" in html


def test_step_surfaces_then_equipment_missing(win):
    win.new_document()
    assert win.import_part(MANDRELS / "wing_skin.step")
    m = win.doc.part_mesh()
    up = m.face_normals[:, 2] > 0.9
    f = int(np.flatnonzero(up)[np.argmax(m.triangles_center[up, 2])])
    win.tools.set_mode("Face")
    win.tools.apply_at(f, m.triangles_center[f], m.face_normals[f])
    q = win.quote
    assert q.make_targets("sanding")
    st = q.states()
    assert st["part"].done and st["surfaces"].done and not st["equipment"].done
    g = win.doc.get("targets").groups[-1]
    assert g.tilt_deg == 10.0
    win.undo_stack.undo()  # one undo step: points and tolerances together
    assert not win.doc.get("targets").points
    win.undo_stack.redo()
    assert not q.run(block=True)
    assert "equipment" in win.hint.text().lower()
    assert not win.doc.get("results")


def test_export_before_run(win, tmp_path):
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    assert win.quote.export(tmp_path) is None
    assert "run" in win.hint.text().lower()
    assert not list(tmp_path.iterdir())
