"""GitHub #8: the connector between the flange and the tool head is drawn, editable in Setup in
every mode, dragged with a handle in the view, optional as collision geometry, and the sample tools
use the free spline the tool optimizer reshapes."""

from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_sample_tools_are_splines_with_the_old_nominal_shape():
    from core.tool import ToolModel, load_tool
    from doc.tool_shape import free_keys

    for name, length in (("orbital_sander", 0.15), ("scanner", 0.1)):
        ee = load_tool(name)
        assert ee.extension.type == "pose", name
        assert {"z", "rx_deg", "ry_deg"} <= set(free_keys(ee)), name
        tm = ToolModel(ee, ROOT / ee.urdf)
        P = tm.connector_points()
        # nominal: straight up from the mount, as long as the old tool
        assert np.allclose(P[-1] - P[0], [0, 0, length]) and np.allclose(P[:, :2], P[0, :2])


def test_drag_values():
    from core.tool import load_tool
    from doc.tool_shape import drag_value, set_type

    ee = load_tool("orbital_sander")
    z0 = ee.extension.nominal.z
    assert drag_value(ee, "move", 2, 0.05).extension.nominal.z == pytest.approx(z0 + 0.05)
    assert drag_value(ee, "move", 2, 9.0).extension.nominal.z == pytest.approx(ee.extension.z[1])  # clipped
    assert drag_value(ee, "turn", 0, np.radians(20)).extension.nominal.rx_deg == pytest.approx(20)
    bent = set_type(ee, "bent").model_copy()
    bent = bent.model_copy(update={"extension": bent.extension.model_copy(update={"theta_deg": (0.0, 45.0)})})
    L0 = bent.extension.nominal.L
    assert drag_value(bent, "move", 2, 0.1).extension.nominal.L == pytest.approx(L0 + 0.1)
    assert drag_value(bent, "turn", 0, np.radians(30)).extension.nominal.theta_deg == pytest.approx(30)
    assert drag_value(bent, "move", 0, 0.1) == bent  # not a value of a bent tool


def test_connector_collision_tick():
    from core.collision import CollisionScene
    from core.robot import Robot
    from core.tool import ToolModel, load_tool
    from doc.tool_shape import set_collision

    r = Robot.from_registry("ur20")
    ee = load_tool("orbital_sander")
    on = CollisionScene(r, ToolModel(ee, ROOT / ee.urdf), None, np.eye(4), None)
    off_ee = set_collision(ee, False)
    assert not off_ee.extension.collision
    off = CollisionScene(r, ToolModel(off_ee, ROOT / ee.urdf), None, np.eye(4), None)
    ext = [g for g in on.gm.geometryObjects if g.name.startswith("tool_ext_")]
    assert ext and not [g for g in off.gm.geometryObjects if g.name.startswith("tool_ext_")]


@pytest.mark.gui
def test_connector_drawn_edited_and_dragged(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow
    from core.tool import load_tool

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        w.set_advanced(False)
        assert w.view.connector_actor is not None  # drawn
        s = w.setup
        assert s.tool_shape.isVisibleTo(s) and s.tool_shape.collision.isChecked()
        # a dragged connector end changes the nominal shape, one undo step per drag
        L0 = w.doc.get("tool").extension.nominal.L
        w.mover.attach("tool")
        assert w.mover.item == "tool" and w.mover.gizmo.visible
        n = w.undo_stack.count()
        w.mover.start()
        w.mover.drag("move", 2, 0.03)
        w.mover.drag("move", 2, 0.06)
        w.mover.end()
        assert w.doc.get("tool").extension.nominal.L == pytest.approx(L0 + 0.06)
        assert w.undo_stack.count() == n + 1
        w.undo_stack.undo()
        assert w.doc.get("tool").extension.nominal.L == pytest.approx(L0)
        # collision tick
        s.tool_shape.collision.setChecked(False)
        assert not w.doc.get("tool").extension.collision
        w.undo_stack.undo()
        # a tool optimizer design is shown before it is used
        ee = load_tool("orbital_sander")
        w.view.preview_connector(ee.extension.nominal.model_copy(update={"z": 0.3}))
        assert w.view.preview_actor is not None
        w.view.preview_connector(None)
        assert w.view.preview_actor is None
    finally:
        w.undo_stack.setClean()
        w.close()
