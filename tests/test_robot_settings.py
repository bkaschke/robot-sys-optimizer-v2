"""Robot settings in the Setup panel (phase 13 task 2)."""

from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.gui
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def win(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    assert w.open_folder(ROOT / "examples" / "rail_long_part")
    yield w
    w.undo_stack.setClean()
    w.close()


def test_limits_table(win):
    rs = win.setup.robot_settings
    r = win.doc.robot_model()
    assert rs.table.rowCount() == r.nq
    assert rs.limit(1) == pytest.approx(tuple(np.degrees([r.urdf_lower[1], r.urdf_upper[1]])), abs=0.01)
    n = win.undo_stack.count()
    assert rs.set_limit(1, hi=90.0)
    assert win.undo_stack.count() == n + 1
    lim = win.doc.get("robot").joint_limits_deg
    assert lim is not None and lim[1][1] == pytest.approx(90.0)
    assert np.degrees(win.doc.robot_model().upper[1]) == pytest.approx(90.0)
    win.undo_stack.undo()
    assert win.doc.get("robot").joint_limits_deg is None
    assert rs.limit(1)[1] == pytest.approx(np.degrees(r.urdf_upper[1]), abs=0.01)


def test_limits_must_hold_home(win):
    rs = win.setup.robot_settings
    home = np.degrees(win.doc.home_q())
    n = win.undo_stack.count()
    assert not rs.set_limit(0, lo=home[0] + 5.0, hi=home[0] + 20.0)  # home outside: refused
    assert win.undo_stack.count() == n and win.doc.get("robot").joint_limits_deg is None
    assert "home" in win.hint.text().lower()


def test_defaults_and_home(win):
    rs = win.setup.robot_settings
    assert rs.set_limit(2, lo=-100.0)
    assert rs.use_defaults()
    assert win.doc.get("robot").joint_limits_deg is None
    assert rs.set_home(3, -45.0)
    assert win.doc.get("robot").home_deg[3] == pytest.approx(-45.0)
    assert np.degrees(win.doc.home_q()[3]) == pytest.approx(-45.0)


def test_speeds_form(win):
    rs = win.setup.robot_settings
    assert rs.speeds["joint_speed"].suffix().strip() == "°/s"
    assert rs.speeds["process_speed"].suffix().strip() == "mm/s"
    n = win.undo_stack.count()
    assert rs.set_speed("process_speed", 50.0)  # mm/s shown
    assert win.doc.get("cycle").process_speed == pytest.approx(0.05)
    assert win.undo_stack.count() == n + 1
    assert rs.set_speed("joint_speed", 30.0)
    assert win.doc.get("cycle").joint_speed == pytest.approx(np.radians(30.0))


def test_constant_surface_speed_switch(win):
    rs = win.setup.robot_settings
    assert rs.constant.isChecked()
    rs.constant.setChecked(False)
    assert win.doc.get("cycle").constant_process is False
    win.undo_stack.undo()
    assert win.doc.get("cycle").constant_process is True and rs.constant.isChecked()
