"""Planner options of Advanced mode (phase 14 task 4)."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _doc():
    from doc.files import open_project

    return open_project(ROOT / "examples" / "rail_long_part")


def test_request_reaches_settings():
    from core.cycle_time import CycleSettings
    from doc.extras import CycleSpeeds
    from doc.plan import PlanRequest, settings_for

    d = _doc()
    d.set("cycle", CycleSpeeds(settle_s=3.0))
    base = settings_for(d, PlanRequest())
    assert not base.require_all and not base.require_one_config  # defaults unchanged
    assert isinstance(base.cycle, CycleSettings) and base.cycle.settle_s == 3.0
    st = settings_for(
        d, PlanRequest(refine="gp", require_all=True, require_one_config=True, zoning=False, step_mm=150)
    )
    assert st.refine_method == "gp" and st.require_all and st.require_one_config
    assert st.zoning  # one configuration per group needs zoning
    assert st.candidate_step == pytest.approx(0.15)
    q = settings_for(d, PlanRequest(preset="quick"))
    assert not q.refine and not q.zoning


def test_pareto_objective():
    from doc.plan import PlanRequest, plan

    out = plan(_doc(), PlanRequest(preset="thorough", objective="pareto", zoning=False))
    assert out.plans and all(sol.planner == "pareto" for sol, _ in out.plans)
    assert out.plans[0][0].label.startswith("Pareto 1/")


def test_edge_gaps_become_targets():
    from types import SimpleNamespace

    import numpy as np

    from doc.plan import add_edge_targets

    d = _doc()
    t0 = d.get("targets")
    p0 = t0.points[0]
    gap = SimpleNamespace(p=np.array(p0.p) + [0.01, 0, 0], n=np.array(p0.n), near=p0.id)
    t1 = add_edge_targets(d, SimpleNamespace(gaps=[gap]))
    assert len(t1.points) == len(t0.points) + 1
    assert t1.points[-1].group == p0.group
    assert add_edge_targets(d, SimpleNamespace(gaps=[])) is t0


@pytest.mark.gui
def test_plan_panel_advanced(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        w.set_advanced(False)
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        p = w.plan
        assert p.adv.isHidden()
        p.require_all.setChecked(True)
        assert not p.request().require_all  # advanced settings only count in Advanced mode
        w.set_advanced(True)
        assert not p.adv.isHidden()
        p.refine.setCurrentIndex(p.refine.findData("tpe"))
        p.objective.setCurrentIndex(p.objective.findData("robust"))
        p.include_edges.setChecked(True)
        r = p.request()
        assert r.require_all and r.refine == "tpe" and r.objective == "robust" and r.include_edges
        p.include_edges.setChecked(False)
        p.objective.setCurrentIndex(0)
        p.require_all.setChecked(False)
    finally:
        w.set_advanced(False)
        w.undo_stack.setClean()
        w.close()


@pytest.mark.gui
def test_include_edges_run(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        w.set_advanced(True)
        p = w.plan
        p.preset.setCurrentIndex(p.preset.findData("quick"))
        p.include_edges.setChecked(True)
        n0, u0 = len(w.doc.get("targets").points), w.undo_stack.count()
        assert p.run(block=True) and w.doc.get("results")
        assert w.undo_stack.count() == u0 + 1  # targets (if any gap) and plans: one step
        n1 = len(w.doc.get("targets").points)
        assert n1 >= n0
        w.undo_stack.undo()
        assert len(w.doc.get("targets").points) == n0
    finally:
        w.set_advanced(False)
        w.undo_stack.setClean()
        w.close()
