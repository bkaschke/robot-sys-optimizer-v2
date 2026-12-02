"""Import a part (STEP / mesh) and select its surfaces: Face (STEP), Brush, Fill (design 6.5, 7.1)."""

import shutil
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


def _top_triangle(doc):
    m = doc.part_mesh()
    f = int(np.argmax(m.triangles_center[:, 2] + 10 * (m.face_normals[:, 2] > 0.9)))
    return f, m.triangles_center[f], m.face_normals[f]


def test_face_mode_selects_brep_face(win):
    win.new_document()
    assert win.import_part(MANDRELS / "spar.step")
    doc = win.doc
    assert doc.get("part").units == "mm" and doc.part_faces() is not None
    f, p, n = _top_triangle(doc)
    tools = win.tools
    tools.set_mode("Face")
    tools.apply_at(f, p, n)
    want = np.flatnonzero(doc.part_faces() == doc.part_faces()[f])
    assert sorted(tools.selected) == want.tolist()
    tools.apply_at(f, p, n)  # a second click on the same face unselects it
    assert not tools.selected
    win.undo_stack.undo()  # the import is one undo step
    assert win.doc.get("part") is None


def test_brush_and_fill_on_mesh(win):
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    doc, tools = win.doc, win.tools
    f, p, n = _top_triangle(doc)
    tools.set_mode("Brush +")
    tools.radius_m = 0.05
    tools.apply_at(f, p, n)
    sel = np.array(sorted(tools.selected))
    assert len(sel) > 0
    q = doc.part_mesh().triangles_center[sel]
    assert np.all(np.linalg.norm(q - p, axis=1) < 0.05 + 0.2)  # brush reach + coarse triangles
    tools.set_mode("Brush −")
    tools.apply_at(f, p, n)
    assert f not in tools.selected
    tools.clear()
    tools.set_mode("Fill +")
    tools.apply_at(f, p, n)
    m = doc.part_mesh()
    assert len(tools.selected) > 1
    assert np.all(m.face_normals[sorted(tools.selected), 2] > np.cos(np.radians(60)))
    assert win.view.selection_count() == len(tools.selected)


def test_import_mesh_units(win, tmp_path):
    import trimesh

    src = tmp_path / "box_mm.stl"
    trimesh.creation.box((400, 300, 200)).export(src)  # millimetres
    win.new_document()
    assert win.import_part(src)
    assert win.doc.get("part").units == "mm"
    assert win.doc.part_mesh().extents.max() == pytest.approx(0.4)


def test_import_keeps_points_drops_features(win, tmp_path):
    from doc.targets import GroupFeature

    work = tmp_path / "p"
    shutil.copytree(ROOT / "examples" / "rail_long_part", work)
    assert win.open_folder(work)
    win.doc.set("features", {"top": GroupFeature(faces=[0, 1, 2])})
    n = len(win.doc.get("targets").points)
    assert win.import_part(MANDRELS / "nacelle.stl")
    assert len(win.doc.get("targets").points) == n and win.doc.get("features") == {}
