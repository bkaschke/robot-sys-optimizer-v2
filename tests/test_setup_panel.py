"""Phase 4 'done when': a rail / gantry / mobile cell set up in v2 without v1; an end effector
snapped to the flange by a STEP datum (design 6.8a, 7.6)."""

import numpy as np
import pytest

from core.transforms import pose_to_matrix

pytestmark = pytest.mark.gui


@pytest.fixture
def win(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    w.new_document()
    yield w
    w.undo_stack.setClean()
    w.close()


def test_rail_cell_from_scratch(win):
    s, doc = win.setup, win.doc
    assert s.set_robot("ur20")
    assert s.set_system("rail")
    assert s.set_dof_range("x", -2.0, 2.0)
    assert s.set_tool("orbital_sander")
    b = doc.get("axis")
    assert b.mode == "movable" and b.carrier == "rail" and b.joints.x == (-2.0, 2.0)
    assert doc.get("system").kind == "rail"
    assert doc.get("robot").name == "ur20" and doc.get("tool").name
    # the robot stands on the carriage
    c = doc.carrier()
    v = c.values_for_base(doc.T_world_base())
    assert np.allclose(c.T_world_base(c.clip(v)), doc.T_world_base(), atol=1e-6)
    for k in ("robot", "tool", "axis"):
        assert win.view.actors[k], k
    assert [d.name for d in s.dofs()] == ["x"]
    for _ in range(4):
        win.undo_stack.undo()
    assert doc.get("robot") is None and doc.get("tool") is None and doc.get("axis").mode == "static"


def test_other_systems(win):
    s, doc = win.setup, win.doc
    s.set_robot("ur20")
    assert s.set_system("gantry")
    assert doc.get("axis").carrier == "gantry" and abs(doc.get("axis").T_mount.rpy[0]) > 3
    assert pose_to_matrix(doc.get("robot").base_pose)[2, 2] < -0.99  # hangs upside down
    assert s.set_system("mobile_lift")
    assert [d.name for d in s.dofs()] == ["x", "y", "yaw", "lift"]
    assert s.set_when("lift", "motion") and doc.get("system").lift == "integrated"
    assert s.set_drive("diff") and doc.get("system").drive == "diff"
    assert s.set_robot("ur10e")  # changing the robot keeps the system
    assert doc.get("system").kind == "mobile_lift" and doc.get("axis").joints.lift is not None


def test_bad_range_changes_nothing(win):
    s, doc = win.setup, win.doc
    s.set_robot("ur20")
    s.set_system("rail")
    n, before = win.undo_stack.count(), doc.get("axis")
    assert not s.set_dof_range("x", 3.0, 1.0)
    assert win.undo_stack.count() == n and doc.get("axis") == before
    assert "larger" in win.hint.text()


def test_static_mounts(win):
    s, doc = win.setup, win.doc
    s.set_robot("ur20")
    assert s.set_mount("ceiling", height=3.0)
    assert pose_to_matrix(doc.get("robot").base_pose)[2, 2] < -0.99
    assert s.set_mount("pedestal", height=0.9)
    assert doc.get("system").kind == "pedestal" and doc.get("robot").base_pose.xyz[2] == pytest.approx(0.9)


def test_tool_snapped_to_step_datum(win, tmp_path):
    from tests.step_fixture import probe_step

    s, doc = win.setup, win.doc
    s.set_robot("ur20")
    assert s.import_tool(probe_step(tmp_path))
    assert set(s.datum_names()) == {"CSYS_TCP", "CSYS_FLANGE"}
    assert s.snap_tool("CSYS_FLANGE", flip=True)
    T = pose_to_matrix(doc.get("tool").T_flange_mount)
    assert np.allclose(T[:3, 3], (0, 0, 0.01), atol=1e-9) and np.allclose(T[:3, 2], (0, 0, 1))
    assert s.set_tcp("CSYS_TCP")
    T_ft = doc.tool_model().T_flange_tcp(doc.get("tool").tcps[0].name)
    assert np.allclose(T_ft[:3, 3], (0, 0, 0.14), atol=1e-9)
    assert win.view.actors["tool"]


def test_stayouts(win):
    n = len(win.doc.get("stayouts"))
    assert win.setup.add_stayout() == n
    assert len(win.doc.get("stayouts")) == n + 1 and win.view.actors["stayouts"]
    win.setup.delete_stayout(n)
    assert len(win.doc.get("stayouts")) == n
