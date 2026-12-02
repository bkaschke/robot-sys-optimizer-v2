"""Tolerance Monte Carlo of a plan (phase 14 task 5)."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def planned():
    from doc.files import open_project
    from doc.plan import PlanRequest, plan

    d = open_project(ROOT / "examples" / "rail_long_part")
    sol, res = plan(d, PlanRequest(preset="quick")).plans[0]
    return d, sol, res


def test_zero_tolerance_keeps_the_plan(planned):
    from doc.tolerance import summary, tolerance_of
    from opt.tolerance import ToleranceSettings

    d, sol, res = planned
    r = tolerance_of(d, sol, res, ToleranceSettings(part_mm=0, part_deg=0, station_mm=0, samples=3))
    assert r.points and r.all_reached == pytest.approx(1.0)
    assert all(p.rate == pytest.approx(1.0) for p in r.points.values())
    assert "100 %" in summary(r) and r.key == sol.key


def test_big_offsets_lose_points(planned):
    from doc.tolerance import summary, tolerance_of
    from opt.tolerance import ToleranceSettings

    d, sol, res = planned
    r = tolerance_of(d, sol, res, ToleranceSettings(part_mm=300, part_deg=20, station_mm=200, samples=6))
    assert min(p.rate for p in r.points.values()) < 1.0
    assert "Weakest" in summary(r)


@pytest.mark.gui
def test_plan_panel_tolerance(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        w.set_advanced(False)
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        tb = w.plan.tolerance
        assert tb.isHidden()
        w.set_advanced(True)
        assert not tb.isHidden()
        w.plan.preset.setCurrentIndex(w.plan.preset.findData("quick"))
        assert not tb.run(block=True)  # no plan yet
        assert w.plan.run(block=True)
        tb.samples.setValue(3)
        assert tb.run(block=True)
        assert "samples" in tb.result_label.text()
    finally:
        w.set_advanced(False)
        w.undo_stack.setClean()
        w.close()
