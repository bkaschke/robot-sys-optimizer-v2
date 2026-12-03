"""Jog the arm and the external axis like a teach pendant (design phase 4); Set as home is undoable."""

from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.gui
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def win(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    assert w.open_folder(ROOT / "examples" / "rail_long_part")
    yield w
    w.undo_stack.setClean()
    w.close()


def test_joint_jog(win):
    j = win.jog
    j.set_frame("Joint")
    j.joint_step.setValue(10)
    q0 = j.q.copy()
    assert j.jog(0, +1)
    assert np.degrees(j.q[0] - q0[0]) == pytest.approx(10)
    assert np.allclose(win.view.joints(), j.q)


def test_world_jog_moves_tcp_up(win):
    j = win.jog
    win.view.set_joints(np.radians([0, -100, 100, -90, -90, 0]))  # bent: home is straight up (singular)
    j.set_frame("World")
    j.step.setValue(20)  # mm
    T0 = j.T_world_tcp()
    assert j.jog(2, +1)
    T1 = j.T_world_tcp()
    assert np.allclose(T1[:3, 3] - T0[:3, 3], (0, 0, 0.02), atol=1e-6)
    assert np.allclose(T1[:3, :3], T0[:3, :3], atol=1e-6)


def test_refused_step(win):
    j = win.jog
    j.set_frame("World")
    j.step.setValue(5000)
    q0 = j.q.copy()
    assert not j.jog(0, +1)
    assert np.allclose(j.q, q0) and "cannot jog" in win.hint.text()


def test_axis_slider_moves_base(win):
    j = win.jog
    assert j.axis_names() == ["s"]
    j.set_axis_value("s", 1.0)
    T = win.view.T_base()
    assert T[0, 3] == pytest.approx(1.0) and T[1, 3] == pytest.approx(0.15)


def test_set_home_undo(win):
    j = win.jog
    j.set_frame("Joint")
    j.joint_step.setValue(15)
    j.jog(1, -1)
    j.set_home()
    assert np.allclose(np.radians(win.doc.get("robot").home_deg), j.q)
    win.undo_stack.undo()
    assert win.doc.get("robot").home_deg is None


def test_jog_speed_and_step_mode(win, qtbot):
    """User, 2026-12-02: a jog speed setting. Continuous: held buttons move at the chosen speed;
    Step: one increment per click."""
    j = win.jog
    assert j.mode.currentText() == "Continuous" and j.speed.value() == 25
    j.frame.setCurrentText("World")
    assert j.tick_amount(0) == pytest.approx(0.25 * 0.25 * 0.040)  # m per 40 ms tick
    j.speed.setValue(100)
    assert j.tick_amount(0) == pytest.approx(0.25 * 0.040)
    assert j.tick_amount(3) == pytest.approx(np.radians(45) * 0.040)
    assert j.speed.isVisibleTo(win) and not j.step.isVisibleTo(win)

    j.frame.setCurrentText("Joint")
    j.speed.setValue(50)
    q0 = np.array(win.view.joints(), float)
    j.start(0, +1)
    qtbot.wait(400)
    j.stop()
    moved = np.degrees(np.array(win.view.joints(), float)[0] - q0[0])
    assert 0.25 * 0.4 * 22.5 < moved < 2.0 * 0.4 * 22.5  # about 22.5 deg/s for 0.4 s
    q1 = np.array(win.view.joints(), float)
    qtbot.wait(150)
    assert np.allclose(win.view.joints(), q1)  # released: stopped

    j.mode.setCurrentText("Step")
    assert j.step.isVisibleTo(win) and not j.speed.isVisibleTo(win)
    j.joint_step.setValue(10)
    j.buttons[0][1].click()
    assert np.degrees(np.array(win.view.joints(), float)[0] - q1[0]) == pytest.approx(10)
