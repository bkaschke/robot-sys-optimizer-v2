"""Right-click on a model in the 3D view (user, 2026-12-03): a menu for what is under the cursor
(Properties..., Move, Hide, Select in model tree); a right-drag still zooms. Move also drags the
robot base on a static mount, the rail / gantry frame, and drives a mobile base (no undo)."""

from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.gui


@pytest.fixture
def win(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.resize(1400, 900)
    w.show()
    yield w
    w.undo_stack.setClean()
    w.close()


def _display(w, P):
    ren = w.view.plotter.renderer
    ren.SetWorldPoint(*P, 1.0)
    ren.WorldToDisplay()
    x, y, _ = ren.GetDisplayPoint()
    return int(round(x)), int(round(y))


def _texts(menu):
    return [a.text() for a in menu.actions() if not a.isSeparator()]


def test_item_under_the_cursor_and_its_menu(win):
    w = win
    assert w.open_folder(ROOT / "examples" / "rail_long_part")
    w.view.plotter.render()
    c = (
        np.asarray(w.doc.part_mesh().bounds).mean(axis=0) @ w.doc.T_world_part()[:3, :3].T
        + w.doc.T_world_part()[:3, 3]
    )
    item = w.view.item_at(*_display(w, c))
    assert item in ("part", "targets") or item.startswith("point/")
    m = w.view_menu("part")
    t = _texts(m)
    assert {"Properties...", "Show move handle", "Hide", "Select in model tree"} <= set(t)
    next(a for a in m.actions() if a.text() == "Show move handle").trigger()
    assert w.mover.item == "part" and w.mover.gizmo.visible
    next(a for a in w.view_menu("part").actions() if a.text() == "Hide move handle").trigger()
    assert w.mover.item is None
    next(a for a in m.actions() if a.text() == "Select in model tree").trigger()
    assert w.tree.current_id() == "part"
    next(a for a in w.view_menu("robot").actions() if a.text() == "Properties...").trigger()
    assert w.props.item == "robot" and w.props_dialog.isVisible()
    next(a for a in w.view_menu("robot").actions() if a.text() == "Hide").trigger()
    assert not any(a.GetVisibility() for a in w.view.actors["robot"])
    # a target point: its info and Delete
    pid = w.doc.get("targets").points[0].id
    t = _texts(w.view_menu(f"point/{pid}"))
    assert "Properties..." in t and "Delete target" in t
    # empty space
    assert {"Fit view", "Show all"} <= set(_texts(w.view_menu(None)))
    # a stay-out zone is found by its index (speed zones are drawn too)
    i = w.setup.add_speed_zone()
    j = w.setup.add_stayout()
    z = w.doc.get("stayouts")[j]
    w.view.view("top")
    w.view.plotter.render()
    at = _display(w, np.asarray(z.pose.xyz) + [0, 0, z.size[2]])
    assert w.view.item_at(*at) == f"stayouts/{j}" and i != j


def test_right_click_versus_drag(win):
    w = win
    assert w.open_folder(ROOT / "examples" / "rail_long_part")
    shown = []
    w.view.on_context = lambda x, y: shown.append((x, y))
    w.view._right(100, 100, press=True)
    w.view._right(101, 100, press=False)
    assert shown == [(101, 100)]
    w.view._right(100, 100, press=True)
    w.view._right(160, 100, press=False)  # a drag zooms: no menu
    assert len(shown) == 1


def test_move_robot_base_and_rail_frame(win):
    w = win
    assert w.open_folder(ROOT / "examples" / "rail_long_part")
    assert w.mover.movable("axis") and not w.mover.movable("robot")  # on a rail: the rail moves
    x0 = w.doc.get("axis").pose.xyz[0]
    w.mover.attach("axis")
    w.mover.start()
    w.mover.drag("move", 0, 0.25)
    w.mover.end()
    assert w.doc.get("axis").pose.xyz[0] == pytest.approx(x0 + 0.25)
    w.undo_stack.undo()
    # a static mount: the robot base itself moves
    from app.undo import QtCommand
    from doc.commands import SetItem

    b = w.doc.get("axis").model_copy(update={"mode": "static"})
    w.undo_stack.push(QtCommand(SetItem(w.doc, "axis", b, "static")))
    assert w.mover.movable("robot") and not w.mover.movable("axis")
    y0 = w.doc.get("robot").base_pose.xyz[1]
    n = w.undo_stack.count()
    w.mover.attach("robot")
    w.mover.start()
    w.mover.drag("move", 1, -0.05)
    w.mover.drag("move", 1, -0.1)
    w.mover.end()
    assert w.doc.get("robot").base_pose.xyz[1] == pytest.approx(y0 - 0.1) and w.undo_stack.count() == n + 1
    assert np.allclose(w.view.T_base()[:3, 3], w.doc.T_world_base()[:3, 3])


def test_move_drives_a_mobile_base(win):
    w = win
    assert w.open_folder(ROOT / "examples" / "mobile_lift")
    assert w.mover.movable("axis")
    n = w.undo_stack.count()
    x0 = w.jog.axis_values()["x"]
    w.mover.attach("axis")
    w.mover.start()
    w.mover.drag("move", 0, 0.5)
    w.mover.end()
    assert w.jog.axis_values()["x"] == pytest.approx(x0 + 0.5)
    assert w.undo_stack.count() == n  # driving is not a project edit
