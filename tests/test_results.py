"""Results (review round 2026-12-02): a reach study's summary, per stop and per point, joint plots
from the built paths, CSV export; the Results dock steps through the points."""

from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def planned():
    from doc.files import open_project
    from doc.plan import PlanRequest, plan

    d = open_project(ROOT / "examples" / "rail_long_part")
    sol, res = plan(d, PlanRequest(preset="quick", max_stations=1)).plans[0]
    return d, sol, res


def test_summary(planned):
    from doc.results import summary

    d, sol, res = planned
    s = summary(d, sol, res)
    n = len(d.get("targets").points)
    assert s.points == n and s.stops == len(sol.stations) == 1
    assert s.reached + s.unreached == n and s.unreached == len(sol.unreached) > 0
    assert s.reach_pct == pytest.approx(100 * s.reached / n)
    assert s.config_changes == sum(max(0, len(c) - 1) for c in s.configs_by_stop)
    assert 0 < s.min_manip <= 1 and np.isfinite(s.min_clearance_mm)
    assert s.cycle is None and s.cycle_source == ""
    s2 = summary(d, sol, res, cycle={"total": 12.0, "process": 8.0}, cycle_source="simulated")
    assert s2.cycle["total"] == 12.0 and s2.cycle_source == "simulated"


def test_point_and_stop_rows_and_csv(planned):
    from doc.results import COLUMNS, point_rows, rows_csv, stop_rows

    d, sol, res = planned
    rows = point_rows(d, sol, res)
    assert len(rows) == len(d.get("targets").points)
    assert set(rows[0]) == set(COLUMNS)
    un = [r for r in rows if r["status"] == "unreachable"]
    assert len(un) == len(sol.unreached) and all(r["stop"] == "" and r["why"] for r in un)
    reached = [r for r in rows if r["stop"] != ""]
    assert all(r["stop"] == 1 for r in reached)
    st = stop_rows(d, sol, res)
    assert len(st) == 1 and st[0]["points"] == len(reached)
    text = rows_csv(rows)
    assert text.splitlines()[0] == ",".join(COLUMNS) and len(text.splitlines()) == len(rows) + 1


def test_joint_series():
    from types import SimpleNamespace as Ns

    from doc.results import joint_series

    q = [np.radians([0, 10, 20, 0, 0, 0]) * k for k in range(5)]
    out = Ns(plan=Ns(samples=[Ns(q=x) for x in q] + [Ns(q=None)]), times=[0, 1, 2, 3, 4, 5])
    t, qd, vel = joint_series(out)
    assert t.tolist() == [0, 1, 2, 3, 4] and qd.shape == (5, 6)
    assert np.allclose(vel[:, 2], 20)  # deg/s


@pytest.mark.gui
def test_results_dock(qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        r = w.results
        assert "Run a plan" in r.summary.text()
        w.plan.preset.setCurrentIndex(w.plan.preset.findData("quick"))
        w.plan.max_stations.setValue(1)
        assert w.plan.run(block=True)
        sol = w.doc.get("results")[0]
        assert "Stops" in r.summary.text() and "%" in r.summary.text()
        assert r.points.rowCount() == len(w.doc.get("targets").points)
        assert r.stops.rowCount() == len(sol.stations)
        res = w.plan.point_results[sol.key]
        pid = next(int(i) for i in sol.assignment if int(i) not in sol.unreached)
        row = r.row_of(pid)
        r.points.selectRow(row)
        assert np.allclose(w.view.q, res[pid].q)
        assert w.view.highlight_actor is not None
        r.points.selectRow(r.row_of(int(sol.unreached[0])))  # unreached: highlighted, robot kept
        out = tmp_path / "points.csv"
        assert r.export_csv(out)
        assert out.read_text(encoding="utf-8").startswith("id,group,stop")
        assert "Build the paths" in r.joints_note.text()
        assert w.paths.build(block=True)
        assert r.joint_lines == 6 and "simulated" in r.summary.text()
    finally:
        w.undo_stack.setClean()
        w.close()
