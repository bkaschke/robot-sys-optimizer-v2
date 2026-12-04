"""Stop markers and robot ghosts (design 6.4; user, 2026-12-02)."""

from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def planned():
    from doc.files import open_project
    from doc.plan import PlanRequest, plan

    d = open_project(ROOT / "examples" / "rail_long_part")
    sol, res = plan(d, PlanRequest(preset="quick")).plans[0]
    return d, sol, res


def test_stop_poses(planned):
    from core.export import station_pose
    from doc.ghosts import stop_poses

    d, sol, res = planned
    poses = stop_poses(d, sol, res)
    assert [p.index for p in poses] == list(range(len(sol.stations)))
    for p, st in zip(poses, sol.stations, strict=True):
        assert np.allclose(p.T_world_base, station_pose(d.get("axis"), st, d.T_world_base()))
        assert p.carrier == dict(st.carrier)
    s0 = min(int(i) for i, s in sol.assignment.items() if s == 0)
    assert np.allclose(poses[0].q, res[s0].q)
    home = stop_poses(d, sol, None)  # a plan loaded from a file: no joints
    assert all(np.allclose(p.q, d.home_q()) for p in home)


@pytest.mark.gui
def test_markers_and_ghosts(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        p = w.plan
        p.preset.setCurrentIndex(p.preset.findData("quick"))
        assert p.run(block=True)
        k = len(w.doc.get("results")[0].stations)
        v = w.view
        assert v.stop_actors("markers") == [] and v.stop_actors("ghosts") == []
        p.show_markers.setChecked(True)
        assert len(v.stop_actors("markers")) == 2 * k  # disc + number per stop
        p.show_ghosts.setChecked(True)
        g = v.stop_actors("ghosts")
        n_links = len(v._robot_geo[5])
        assert len(g) >= k * n_links
        assert all(a.GetProperty().GetOpacity() < 0.5 for a in g)
        p.show_plan(99)
        assert v.stop_actors("markers") == [] and v.stop_actors("ghosts") == []
        p.show_plan(0)
        assert len(v.stop_actors("markers")) == 2 * k
        p.show_markers.setChecked(False)
        p.show_ghosts.setChecked(False)
        assert v.stop_actors("markers") == [] and v.stop_actors("ghosts") == []
    finally:
        w.undo_stack.setClean()
        w.close()


@pytest.mark.gui
def test_overlays_follow_document_changes(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow
    from app.undo import QtCommand
    from doc.commands import SetItem

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        p, v = w.plan, w.view
        p.preset.setCurrentIndex(p.preset.findData("quick"))
        assert p.run(block=True)
        p.show_cov.setChecked(True)
        p.show_markers.setChecked(True)
        p.show_ghosts.setChecked(True)
        cov, ghosts = v.coverage_actor, v.stop_actors("ghosts")
        assert cov is not None and ghosts
        # fewer targets: the plans are cleared (GitHub #6) and their overlays go; undo brings them back
        t = w.doc.get("targets")
        new = t.model_copy(update={"points": t.points[:-3]})
        w.undo_stack.push(QtCommand(SetItem(w.doc, "targets", new, "drop points")))
        assert not w.doc.get("results") and v.coverage_actor is None and not v.stop_actors("ghosts")
        w.undo_stack.undo()
        p.show_plan(0)
        assert v.coverage_actor is not None and v.coverage_actor is not cov
        # the robot moved: ghosts drawn again
        ghosts = v.stop_actors("ghosts")
        w.undo_stack.push(QtCommand(SetItem(w.doc, "robot", w.doc.get("robot").model_copy(), "robot")))
        assert v.stop_actors("ghosts") and v.stop_actors("ghosts")[0] is not ghosts[0]
        # another project: nothing of this plan stays in the view
        assert w.open_folder(ROOT / "examples" / "mandrel_spar")
        assert v.stop_actors("markers") == [] and v.stop_actors("ghosts") == []
        assert v.coverage_actor is None
    finally:
        w.undo_stack.setClean()
        w.close()
