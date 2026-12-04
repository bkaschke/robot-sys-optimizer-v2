"""GitHub #3: pick targets on screen (front-facing only; click, lasso, brush), a target's 6-DOF info
in the part frame, and deleting picked targets so they stay deleted when the group is regenerated."""

from pathlib import Path

import numpy as np
import pytest

from core.schema import load_project
from doc.commands import SetItems
from doc.document import Document

EX = Path(__file__).resolve().parents[1] / "examples" / "rail_long_part"


@pytest.fixture
def doc() -> Document:
    return Document(load_project(EX / "project.json"), folder=EX)


def test_screen_picks():
    from doc.target_select import front_facing, in_polygon, nearest, within

    P = np.array([[0, 0, 0], [1, 0, 0], [2, 0, 0]], float)
    N = np.array([[0, 0, 1], [0, 0, -1], [0, 0, 1]], float)
    assert front_facing(P, N, np.array([0, 0, 5.0])).tolist() == [True, False, True]
    xy = np.array([[10, 10], [50, 50], [90, 10]], float)
    square = np.array([[0, 0], [60, 0], [60, 60], [0, 60]], float)
    assert in_polygon(xy, square).tolist() == [True, True, False]
    assert within(xy, (12, 12), 5).tolist() == [True, False, False]
    assert nearest(xy, (52, 47), 8, np.array([True, True, True])) == 1
    assert nearest(xy, (52, 47), 8, np.array([True, False, True])) is None  # hidden: not picked
    assert nearest(xy, (200, 200), 8, np.ones(3, bool)) is None


def test_point_info(doc):
    from doc.target_select import point_info

    pt = doc.get("targets").points[0]
    info = point_info(doc, pt.id)
    assert info["group"] == pt.group
    assert np.allclose(info["xyz_mm"], np.array(pt.p) * 1000)
    from core.transforms import rpy_to_matrix

    z = rpy_to_matrix(np.radians(info["rpy_deg"]))[:, 2]
    assert np.allclose(z, pt.n, atol=1e-9)  # the target's z is its outward normal (part frame)
    assert "P" in info["name"] and str(pt.id) in info["name"]


def test_delete_ids_stays_deleted_on_regenerate(doc):
    from doc.target_select import delete_ids
    from doc.targets import GroupFeature, regenerate

    mesh = doc.part_mesh()
    faces = [int(i) for i in np.flatnonzero(mesh.face_normals[:, 2] > 0.5)]
    tg, feats = regenerate(doc, "top", GroupFeature(faces=faces, row_mm=100.0, col_mm=100.0))
    doc.set("targets", tg)
    doc.set("features", feats)
    top = [p for p in doc.get("targets").points if p.group == "top"]
    gone = {top[0].id, top[3].id}
    SetItems(doc, delete_ids(doc, gone), "Delete").redo()
    left = [p for p in doc.get("targets").points if p.group == "top"]
    assert len(left) == len(top) - 2 and not gone & {p.id for p in left}
    tg2, _ = regenerate(doc, "top", doc.get("features")["top"])  # e.g. a changed spacing later
    assert len([p for p in tg2.points if p.group == "top"]) == len(top) - 2


@pytest.mark.gui
def test_select_targets_in_view_and_tree(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow
    from app.pick_tools import MODES

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.resize(1400, 900)
    w.show()
    try:
        assert w.open_folder(EX)
        assert "Select points" in MODES and "Brush points" in MODES
        doc, tools = w.doc, w.tools
        pts = doc.get("targets").points
        group = pts[0].group
        # the tree lists a group's points, a page at a time
        assert f"point/{pts[0].id}" in w.tree._items
        w.tree.select(f"point/{pts[0].id}")
        assert tools.points == {pts[0].id} and w.view.point_selection_actor is not None
        assert "rx" in w.props.summary.text() and "part frame" in w.props.summary.text()
        # click on a target in the view selects it (and its row)
        w.set_tool_mode("Select points")
        w.view.view("top")
        xy, front = tools.projected()
        k = int(np.flatnonzero(front)[len(np.flatnonzero(front)) // 2])
        tools.click_points(xy[k], ctrl=False)
        pid = pts[k].id
        assert tools.points == {pid} and w.tree.current_id() == f"point/{pid}"
        tools.click_points(xy[k + 1], ctrl=True)  # Ctrl+click adds
        assert tools.points == {pid, pts[k + 1].id}
        # lasso around everything in view: all the front-facing targets
        lo, hi = xy[front].min(axis=0) - 5, xy[front].max(axis=0) + 5
        tools.lasso_points(np.array([lo, [hi[0], lo[1]], hi, [lo[0], hi[1]]]), ctrl=False)
        assert tools.points == {pts[i].id for i in np.flatnonzero(front)}
        # brush adds the points under it
        tools.clear_points()
        tools.brush_points(xy[k], ctrl=False)
        assert pid in tools.points
        # delete the selection: one undo step
        n = len(doc.get("targets").points)
        sel = set(tools.points)
        assert w.delete_selected_points()
        assert len(doc.get("targets").points) == n - len(sel) and not tools.points
        w.undo_stack.undo()
        assert len(doc.get("targets").points) == n
        assert group
    finally:
        w.undo_stack.setClean()
        w.close()
