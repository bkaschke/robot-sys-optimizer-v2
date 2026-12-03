"""Tool geometry optimization: generative end effector design (phase 14 task 3)."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _doc():
    from doc import tool_shape as ts
    from doc.files import open_project

    d = open_project(ROOT / "examples" / "rail_long_part")
    ee = ts.set_type(d.get("tool"), "straight")
    d.set("tool", ts.set_range(ee, "L", 0.05, 0.4))
    return d


@pytest.fixture(scope="module")
def result():
    from doc.tool_opt import ToolOptRequest, optimize_tool

    d = _doc()
    r = optimize_tool(d, ToolOptRequest(L_tol_mm=20, coarse_samples=4, shape_evals=4))
    return d, r


def test_designs_found(result):
    d, r = result
    assert r.designs and r.samples
    best = r.designs[0]
    total = len(d.get("targets").points)
    assert len(best.solution.assignment) == max(len(x.solution.assignment) for x in r.designs)
    assert 0.05 - 1e-9 <= best.values.L <= 0.4 + 1e-9
    if best.feasible:
        assert len(best.solution.assignment) == total
    assert d.get("results") == [] or all(s.key != best.solution.key for s in d.get("results"))


def test_use_design(result):
    from doc.tool_opt import design_text, use_design

    d, r = result
    vals = use_design(d, r.designs[0])
    assert set(vals) == {"tool", "results"}
    assert vals["tool"].extension.nominal.L == pytest.approx(r.designs[0].values.L)
    assert vals["tool"].extension.L == d.get("tool").extension.L  # ranges kept
    assert design_text(r.designs[0]).startswith("L ")


def test_nothing_to_optimize():
    from doc import tool_shape as ts
    from doc.files import open_project
    from doc.tool_opt import why_not_tool_opt

    d = open_project(ROOT / "examples" / "rail_long_part")
    ee = ts.set_type(d.get("tool"), "straight")
    d.set("tool", ts.set_range(ee, "L", 0.2, 0.2))
    assert "nothing to optimize" in why_not_tool_opt(d)


@pytest.mark.gui
def test_plan_panel_tool_opt(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow
    from doc.tool_opt import ToolOptRequest

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        to = w.plan.tool_opt
        d = _doc()
        w.doc.set("tool", d.get("tool"))
        to.update_state()
        assert to.btn.isEnabled()
        assert to.run(block=True, req=ToolOptRequest(L_tol_mm=40, coarse_samples=3, shape_evals=2))
        assert to.table.rowCount() >= 1
        tool0, n = w.doc.get("tool"), w.undo_stack.count()
        assert to.use(0)
        assert w.undo_stack.count() == n + 1 and w.doc.get("results")
        assert w.doc.get("tool") != tool0
        w.undo_stack.undo()
        assert w.doc.get("tool") == tool0
    finally:
        w.undo_stack.setClean()
        w.close()


def test_tool_only_keeps_the_stops():
    """User, 2026-12-02: optimize the tool without moving the stops (the chosen plan's)."""
    from doc.plan import PlanRequest, plan
    from doc.tool_opt import ToolOptRequest, optimize_tool

    d = _doc()
    sol, _ = plan(d, PlanRequest(preset="quick")).plans[0]
    r = optimize_tool(d, ToolOptRequest(L_tol_mm=20, coarse_samples=4, shape_evals=4), keep=sol)
    assert r.designs
    for des in r.designs:
        got = [dict(s.carrier) for s in des.solution.stations]
        assert got == [dict(s.carrier) for s in sol.stations]
    assert "keeping" in r.message


def test_tool_only_needs_a_plan():
    from doc.tool_opt import ToolOptRequest, optimize_tool

    with pytest.raises(ValueError, match="plan"):
        optimize_tool(_doc(), ToolOptRequest(keep_stops=True))
