"""Reduced-speed zones and the reach envelope (phase 14 task 8)."""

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


def test_reach_spheres(planned):
    from doc.safety import reach_spheres

    d, sol, _ = planned
    sph = reach_spheres(d, sol)
    assert len(sph) == len(sol.stations)
    reach = d.robot_model().spec.reach_m
    assert all(r > reach for _, r in sph)


def test_speed_zone_slows_the_cycle(planned):
    from core.schema import Pose
    from doc.paths import PathSettings, build_paths
    from doc.safety import label, new_speed_zone

    d, sol, res = planned
    fast = build_paths(d, sol, res, PathSettings()).cycle["total"]
    P = np.array([p.p for p in d.get("targets").points])
    Tp = d.T_world_part()
    W = P @ Tp[:3, :3].T + Tp[:3, 3]
    lo, hi = W.min(axis=0) - 0.5, W.max(axis=0) + 0.5
    z = new_speed_zone([], 20.0).model_copy(
        update={"size": tuple(hi - lo), "pose": Pose(xyz=((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]))}
    )
    assert "20 % speed" in label(z)
    d.set("stayouts", [z])
    try:
        slow = build_paths(d, sol, res, PathSettings()).cycle["total"]
    finally:
        d.set("stayouts", [])
    assert slow > fast * 1.2


@pytest.mark.gui
def test_setup_speed_zone_and_envelope(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        s = w.setup
        n = w.undo_stack.count()
        k = s.add_speed_zone()
        z = w.doc.get("stayouts")[k]
        assert z.speed_pct == 25.0 and w.undo_stack.count() == n + 1
        assert "speed" in s.stayouts.item(k).text()
        assert s.set_speed_pct(k, 50.0) and w.doc.get("stayouts")[k].speed_pct == 50.0
        assert w.view.speed_zone_actors()
        w.set_advanced(True)
        p = w.plan
        p.preset.setCurrentIndex(p.preset.findData("quick"))
        assert p.run(block=True)
        p.show_envelope.setChecked(True)
        assert len(w.view.envelope_actors()) == len(w.doc.get("results")[0].stations)
        p.show_envelope.setChecked(False)
        assert not w.view.envelope_actors()
    finally:
        w.set_advanced(False)
        w.undo_stack.setClean()
        w.close()
