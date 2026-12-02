"""Paths advanced options and coordinated motion (phase 14 task 11)."""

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


def test_timing_option(planned):
    from doc.paths import PathSettings, build_paths

    d, sol, res = planned
    s = dict(step_mm=50, motion_check=False, spin_opt=False)
    topp = build_paths(d, sol, res, PathSettings(**s, timing="topp"))
    trap = build_paths(d, sol, res, PathSettings(**s, timing="trapezoid"))
    assert topp.cycle["total"] != pytest.approx(trap.cycle["total"], rel=1e-6)


def test_coordinated_moves_the_carrier_while_working(planned):
    from doc.paths import PathSettings, build_paths

    d, sol, res = planned
    out = build_paths(d, sol, res, PathSettings(step_mm=50, motion_check=False, coordinated=True))
    s = [sm.carrier["s"] for sm in out.plan.samples if not sm.kind and sm.carrier]
    assert len(s) > 1 and max(s) - min(s) > 0.05
    assert out.cycle["total"] > 0


def test_coordinated_needs_rail_or_gantry():
    from doc.files import open_project
    from doc.paths import PathSettings, build_paths
    from doc.plan import PlanRequest, plan

    d = open_project(ROOT / "examples" / "mobile_amr")
    sol, res = plan(d, PlanRequest(preset="quick")).plans[0]
    with pytest.raises(ValueError, match="rail or a gantry"):
        build_paths(d, sol, res, PathSettings(coordinated=True))


@pytest.mark.gui
def test_paths_panel_advanced(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        w.set_advanced(False)
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        pp = w.paths
        pp.adv_coordinated.setChecked(True)
        pp.adv_timing.setCurrentIndex(pp.adv_timing.findData("trapezoid"))
        assert pp.adv.isHidden()
        assert not pp.settings().coordinated and pp.settings().timing == "topp"  # basic mode: defaults
        w.set_advanced(True)
        s = pp.settings()
        assert s.coordinated and s.timing == "trapezoid"
        pp.adv_order.setCurrentIndex(pp.adv_order.findData("gtsp"))
        pp.adv_between.setCurrentIndex(pp.adv_between.findData("home"))
        pp.adv_spin.setChecked(False)
        pp.adv_smooth.setChecked(False)
        s = pp.settings()
        assert s.order == "gtsp" and s.between == "home" and not s.spin_opt and not s.smooth
    finally:
        w.set_advanced(False)
        w.undo_stack.setClean()
        w.close()
