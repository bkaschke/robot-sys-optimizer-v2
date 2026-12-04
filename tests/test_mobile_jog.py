"""GitHub #4: a mobile base jogs without X / Y limits, with arrow steps in the base's or the world's
frame, and a joystick pad (speed grows with the distance from the centre)."""

from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_step_and_free_clip():
    from doc.mobile_jog import free_clip, step

    v = {"x": 0.0, "y": 0.0, "yaw": np.pi / 2, "lift": 0.0}
    s = step(v, forward=0.1, left=0.0, turn=0.0, frame="base")
    assert np.allclose([s["x"], s["y"]], [0.0, 0.1])  # forward = the base's front (+y here)
    s = step(v, forward=0.1, left=0.0, turn=0.0, frame="world")
    assert np.allclose([s["x"], s["y"]], [0.1, 0.0])
    s = step(v, 0.0, 0.0, np.pi, "base")
    assert -np.pi <= s["yaw"] <= np.pi and np.isclose(abs(s["yaw"]), np.pi / 2)

    class C:
        kind = "mobile"
        dofs = ("x", "y", "yaw", "lift")
        bounds = ((-4, 4), (-4, 4), (-np.pi, np.pi), (0, 1))

        def clip(self, v):
            return {
                n: float(np.clip(v.get(n, lo), lo, hi))
                for n, (lo, hi) in zip(self.dofs, self.bounds, strict=True)
            }

    out = free_clip(C(), {"x": 50.0, "y": -30.0, "yaw": 7.0, "lift": 3.0})
    assert out["x"] == 50.0 and out["y"] == -30.0 and out["lift"] == 1.0 and -np.pi <= out["yaw"] <= np.pi


@pytest.mark.gui
def test_mobile_jog_panel(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "mobile_lift")
        j = w.jog
        assert j.drive_box.isVisibleTo(j)
        j.set_axis_value("x", 50.0)  # far past the old +-4 m
        assert j.axis_values()["x"] == pytest.approx(50.0)
        assert np.isclose(w.view.T_base()[0, 3] - j._carrier().T_world_base(j.axis_values())[0, 3], 0)
        xs = [np.asarray(a.GetBounds())[[0, 1]].mean() for a in w.view.actors["axis"]]
        assert max(xs) > 45.0  # the base bodies went with it, past the old limit
        j.set_axis_value("yaw", np.pi / 2)
        j.drive_step.setCurrentIndex(j.drive_step.findData(0.1))
        j.drive_frame.setCurrentText("Base")
        x0, y0 = j.axis_values()["x"], j.axis_values()["y"]
        j.arrow("forward")
        assert np.allclose([j.axis_values()["x"] - x0, j.axis_values()["y"] - y0], [0, 0.1], atol=1e-9)
        j.drive_frame.setCurrentText("World")
        j.arrow("left")  # world frame: left = +y
        assert j.axis_values()["y"] - y0 == pytest.approx(0.2) and j.axis_values()["x"] == pytest.approx(x0)
        x1 = j.axis_values()["x"]
        j.pad.set_vector(0.0, 1.0)  # full forward on the pad (world frame now: +x)
        j.drive_tick(0.1)
        assert j.axis_values()["x"] - x1 == pytest.approx(0.1 * j.MAX_DRIVE)
        j.pad.set_vector(0.0, 0.0)
        assert not j.pad.active()
    finally:
        w.undo_stack.setClean()
        w.close()
