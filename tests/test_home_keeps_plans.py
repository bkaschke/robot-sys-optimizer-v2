"""GitHub #15: a new robot home keeps the plans (the station planner never uses it) and drops only the
built paths, with a note; other robot changes still clear the plans (#6)."""

from pathlib import Path

import numpy as np
import pytest

from core.schema import Solution, Station

ROOT = Path(__file__).resolve().parents[1]


def _doc_with_plan():
    from doc.files import open_project

    doc = open_project(ROOT / "examples" / "rail_long_part")
    sol = Solution(label="Plan A", id="a", stations=[Station(xyz=(0, 0, 0))])
    doc.set("results", [sol])
    doc.record_study(sol)
    return doc, sol


def test_home_change_keeps_plans_and_their_record():
    from doc.commands import SetItem

    doc, sol = _doc_with_plan()
    r = doc.get("robot")
    cmd = SetItem(doc, "robot", r.model_copy(update={"home_deg": [10.0, -80, 70, -80, -90, 0]}), "Set home")
    cmd.redo()
    assert doc.get("results") == [sol] and doc.out_of_date(sol.key) == []
    cmd.undo()
    # another robot change still clears them
    x, y, z = r.base_pose.xyz
    moved = r.model_copy(update={"base_pose": r.base_pose.model_copy(update={"xyz": (x + 0.1, y, z)})})
    cmd = SetItem(doc, "robot", moved, "Move robot")
    cmd.redo()
    assert doc.get("results") == [] and "robot" in doc.take_note()
    cmd.undo()
    assert doc.get("results") == [sol]


def test_old_records_still_match():
    """A plan recorded with the full robot hash (before #15) is still up to date when nothing changed."""
    doc, sol = _doc_with_plan()
    doc.study_inputs[sol.key]["robot"] = doc.item_hash("robot")
    assert doc.out_of_date(sol.key) == []


@pytest.mark.gui
def test_set_home_drops_paths_not_plans(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        assert w.plan.run(block=True)
        pp = w.paths
        assert pp.build(block=True) and pp.play_btn.isEnabled()
        n = len(w.doc.get("results"))
        q = np.array(w.jog.q, float)
        q[0] += np.radians(20)
        w.view.set_joints(q)
        assert w.jog.set_home()
        assert len(w.doc.get("results")) == n  # plans kept
        assert pp.out is None and not pp.play_btn.isEnabled() and pp.bar_build.isVisibleTo(w)
        assert "home" in w.hint.text().lower()
        assert pp.build(block=True) and pp.play_btn.isEnabled()
        assert np.allclose(pp.out.home_q, w.doc.home_q())
    finally:
        w.undo_stack.setClean()
        w.close()
