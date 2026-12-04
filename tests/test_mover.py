"""Move the part, stay-out zones and speed zones with a handle in the view (review round
2026-12-02): select one in the model tree; a drag snaps to 10 mm / 5 deg and is one undo step."""

from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.gui
ROOT = Path(__file__).resolve().parents[1]


def test_move_part_and_zone(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow
    from doc.safety import new_speed_zone

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        m = w.mover
        assert not m.gizmo.visible
        w.tree.select("part")
        assert m.item == "part" and m.gizmo.visible
        x0 = np.array(w.doc.get("part").pose.xyz)
        n0 = w.undo_stack.count()
        m.start()
        m.drag("move", 0, 0.1234)
        m.drag("move", 0, 0.2468)  # the same drag: one undo step
        m.end()
        x1 = np.array(w.doc.get("part").pose.xyz)
        assert x1[0] - x0[0] == pytest.approx(0.25)  # snapped to 10 mm
        assert w.undo_stack.count() == n0 + 1
        assert np.allclose(m.gizmo.T[:3, 3], w.doc.T_world_part()[:3, 3])  # the handle follows
        w.undo_stack.undo()
        assert np.allclose(w.doc.get("part").pose.xyz, x0)

        w.doc.set("stayouts", [*w.doc.get("stayouts"), new_speed_zone(w.doc.get("stayouts"))])
        k = len(w.doc.get("stayouts")) - 1
        assert f"stayouts/{k}" in w.tree._items
        w.tree.select(f"stayouts/{k}")
        assert m.item == f"stayouts/{k}"
        z0 = w.doc.get("stayouts")[k].pose
        m.start()
        m.drag("turn", 2, np.radians(31))
        m.end()
        z1 = w.doc.get("stayouts")[k].pose
        assert np.degrees(z1.rpy[2] - z0.rpy[2]) == pytest.approx(30)  # snapped to 5 deg
        assert np.allclose(z1.xyz, z0.xyz)
        w.snap_action.setChecked(False)
        m.start()
        m.drag("move", 1, 0.0123)
        m.end()
        assert w.doc.get("stayouts")[k].pose.xyz[1] - z0.xyz[1] == pytest.approx(0.0123)
        w.tree.select("robot")
        assert not m.gizmo.visible
    finally:
        w.undo_stack.setClean()
        w.close()


def test_zone_typed_values(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow
    from doc.safety import new_speed_zone

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        w.doc.set("stayouts", [*w.doc.get("stayouts"), new_speed_zone(w.doc.get("stayouts"))])
        k = len(w.doc.get("stayouts")) - 1
        p = w.props
        p.show_item(f"stayouts/{k}")
        assert p.pose_box.isVisibleTo(p)
        p.fields["x"].setValue(1234.0)
        assert w.doc.get("stayouts")[k].pose.xyz[0] == pytest.approx(1.234)
    finally:
        w.undo_stack.setClean()
        w.close()


def test_handle_hides(qtbot, monkeypatch):
    """GitHub #11: the handle goes when the selection is cleared, on Esc, when a plan runs, and from
    the right-click menu (Show / Hide move handle)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QAction, QKeySequence
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        m = w.mover

        def menu(text):
            return next(a for a in w.tree.context_actions("part") if a.text() == text)

        w.tree.select("part")
        assert m.gizmo.visible
        menu("Hide move handle").trigger()
        assert not m.gizmo.visible
        menu("Show move handle").trigger()
        assert m.gizmo.visible and m.item == "part"
        w.tree.clearSelection()
        w.tree.setCurrentItem(None)
        assert not m.gizmo.visible
        w.tree.select("part")
        esc = [a for a in w.findChildren(QAction) if a.shortcut() == QKeySequence(Qt.Key.Key_Escape)]
        assert esc == [w.clear_action]  # one Esc action: two would make the key ambiguous
        w.clear_action.trigger()
        assert not m.gizmo.visible
        menu("Show move handle").trigger()
        w.plan.preset.setCurrentIndex(w.plan.preset.findData("quick"))
        assert w.plan.run(block=True)
        assert not m.gizmo.visible
    finally:
        w.undo_stack.setClean()
        w.close()
