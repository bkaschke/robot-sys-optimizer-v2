"""Phase 3 'done when': targets made on a STEP face by click and on a mesh by brush, path previewed;
regenerating on a setting change is one undo step; hand edits go into the feature."""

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


def _top_face(doc, n_min=0.9):
    m = doc.part_mesh()
    up = m.face_normals[:, 2] > n_min
    f = int(np.flatnonzero(up)[np.argmax(m.triangles_center[up, 2])])
    return f, m.triangles_center[f], m.face_normals[f]


def _points(doc, group):
    return [p for p in doc.get("targets").points if p.group == group]


def test_step_face_click_to_path(win):
    win.new_document()
    assert win.import_part(MANDRELS / "wing_skin.step")
    doc, tools, panel = win.doc, win.tools, win.targets
    tools.set_mode("Face")
    tools.apply_at(*_top_face(doc))
    panel.method.setCurrentIndex(panel.method.findData("grid"))
    panel.fields["row_mm"].setValue(400)
    panel.fields["col_mm"].setValue(400)
    assert panel.generate()
    name = panel.current_group()
    pts = _points(doc, name)
    assert len(pts) > 20
    assert all(p.n[2] > 0.5 for p in pts)
    panel.show_path.setChecked(True)
    assert panel.path_view.actors and "m" in panel.info.text()
    win.undo_stack.undo()
    assert not _points(doc, name) and name not in doc.get("features")


def test_mesh_brush_and_live_regenerate(win):
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    doc, tools, panel = win.doc, win.tools, win.targets
    f, p, n = _top_face(doc)
    tools.set_mode("Brush +")
    tools.radius_m = 0.25
    for dx in (0.0, 0.2, 0.4):
        tools.apply_at(f, p + np.array([dx, 0, 0]), n, first=dx == 0.0)
    brushed = set(tools.selected)
    panel.new_group()
    panel.fields["row_mm"].setValue(50)
    panel.fields["col_mm"].setValue(50)
    assert panel.generate()
    name = panel.current_group()
    m = doc.part_mesh()
    P = np.array([q.p for q in _points(doc, name)])
    near = m.nearest.on_surface(P)[2]
    touching = m.face_adjacency[np.isin(m.face_adjacency, list(brushed)).any(1)].ravel()
    assert set(near.tolist()) <= brushed | set(touching.tolist())  # on the brushed area (or its rim)
    n1, depth = len(P), win.undo_stack.count()
    panel.fields["row_mm"].setValue(40)
    panel.fields["row_mm"].setValue(25)  # one field edit: merged into one undo step
    assert len(_points(doc, name)) > n1
    assert win.undo_stack.count() == depth + 1
    win.undo_stack.undo()
    assert len(_points(doc, name)) == n1


def test_hand_edits_go_into_the_feature(win):
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    doc, tools, panel = win.doc, win.tools, win.targets
    tools.set_mode("Fill +")
    tools.apply_at(*_top_face(doc))
    panel.new_group()
    assert panel.generate()
    name = panel.current_group()
    n0 = len(_points(doc, name))
    f, p, n = _top_face(doc)
    tools.set_mode("Add point")
    tools.apply_at(f, p, n)
    assert len(_points(doc, name)) == n0 + 1 and doc.get("features")[name].added
    q = np.array(_points(doc, name)[0].p)
    tools.set_mode("Delete points")
    tools.radius_m = 0.001
    tools.stroke += 1
    tools.apply_at(f, q, n)
    assert len(_points(doc, name)) == n0 and doc.get("features")[name].removed


def test_empty_selection_message(win):
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    win.targets.new_group()
    n = len(win.doc.get("targets").points)
    assert not win.targets.generate()
    assert "elect" in win.hint.text()
    assert len(win.doc.get("targets").points) == n
