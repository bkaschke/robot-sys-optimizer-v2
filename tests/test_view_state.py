"""Per-item view settings (review round 2026-12-02): opacity and coordinate frames (world, part,
robot base, tool TCP) from the model tree's right-click menu, saved with the project; Properties
for every tree item."""

from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_view_state_saved(tmp_path):
    from doc.extras import ViewState
    from doc.files import open_project, save_project

    d = open_project(ROOT / "examples" / "rail_long_part")
    assert d.get("view") == ViewState()
    d.set("view", ViewState(opacity={"part": 0.4}, frames={"robot": 0.3}))
    save_project(d, tmp_path / "p")
    d2 = open_project(tmp_path / "p")
    assert d2.get("view").opacity == {"part": 0.4} and d2.get("view").frames == {"robot": 0.3}
    assert not [s for s in d2.project.results if d2.out_of_date(s.key) not in ([], ["v1"])]


@pytest.mark.gui
def test_opacity_frames_and_properties(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        v, t = w.view, w.tree
        acts = [a.text() for a in t.context_actions("part")]
        assert "Opacity..." in acts and "Show coordinate frame" in acts
        op0 = v.actors["part"][0].GetProperty().GetOpacity()
        w.set_opacity("part", 0.4)
        assert v.actors["part"][0].GetProperty().GetOpacity() == pytest.approx(0.4 * op0)
        w.undo_stack.undo()
        assert v.actors["part"][0].GetProperty().GetOpacity() == pytest.approx(op0)

        w.set_frame("robot", 0.3)
        assert "robot" in v.frame_actors
        b = v.frame_actors["robot"][0].GetBounds()
        assert max(b[1] - b[0], b[3] - b[2], b[5] - b[4]) == pytest.approx(0.3, rel=0.05)
        assert "Hide coordinate frame" in [a.text() for a in t.context_actions("robot")]
        w.set_frame("tool", 0.1)
        m0 = np.array(v.frame_actors["tool"][0].user_matrix)
        q = np.array(v.joints(), float)
        q[0] += 0.3
        v.set_joints(q)
        assert not np.allclose(np.array(v.frame_actors["tool"][0].user_matrix), m0)  # follows the TCP
        assert "Show flange frame" in [a.text() for a in t.context_actions("tool")]
        w.set_frame("flange", 0.1)
        assert np.allclose(
            np.array(v.frame_actors["flange"][0].user_matrix)[:3, 3], v.frame_pose("flange")[:3, 3]
        )
        w.set_frame("robot", None)
        assert "robot" not in v.frame_actors
        w.world_frame_action.trigger()
        assert "world" in v.frame_actors

        p = w.props
        for k in list(t._items):
            p.show_item(k)
            assert p.summary.text() or p.pose_box.isVisibleTo(p), k
        p.show_item("part")
        assert "mm" in p.summary.text()
    finally:
        w.undo_stack.setClean()
        w.close()
