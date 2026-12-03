"""Smoothness of built paths in Results (review round 2026-12-02): peak joint speed (and share of
its limit), peak jerk, reconfigurations, time stopped, surface speed held, and a 0-100 score."""

from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def built():
    from doc.files import open_project
    from doc.paths import build_paths
    from doc.plan import PlanRequest, plan

    d = open_project(ROOT / "examples" / "rail_long_part")
    sol, res = plan(d, PlanRequest(preset="quick")).plans[0]
    return d, sol, res, build_paths(d, sol, res)


def test_smoothness_numbers(built):
    from doc.results import joint_series, smoothness

    d, _sol, _res, out = built
    m = smoothness(d, out)
    t, q, _vel = joint_series(out)
    dt = np.diff(t)
    seg = np.abs(np.diff(q, axis=0))[dt > 1e-9] / dt[dt > 1e-9, None]  # per sample step
    assert m["peak_speed_deg_s"] == pytest.approx(seg.max(), rel=1e-6)
    assert 0 < m["peak_speed_pct"] <= 101  # of the slowest limit among the joints at their peak
    assert m["peak_jerk_deg_s3"] >= 0
    assert m["reconfigurations"] == out.plan.counts()["reconfigure"]
    assert 0 <= m["stopped_s"] <= out.cycle["total"] + 1e-6
    assert m["stopped_s"] >= out.cycle["settle"] - 1e-6  # settling is time stopped
    assert 0 < m["surface_held_pct"] <= 100
    assert 0 <= m["score"] <= 100


def test_score_falls_with_reconfigurations(built):
    from doc.results import score

    base = dict(surface_held_pct=100.0, stopped_s=0.0, total_s=100.0, reconfigurations=0)
    assert score(**base) == pytest.approx(100.0)
    assert score(**{**base, "reconfigurations": 3}) < score(**{**base, "reconfigurations": 1}) < 100
    assert score(**{**base, "stopped_s": 50.0}) == pytest.approx(50.0)
    assert score(**{**base, "surface_held_pct": 80.0}) == pytest.approx(80.0)


@pytest.mark.gui
def test_results_panel_shows_motion(qtbot, monkeypatch, built):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        w.plan.preset.setCurrentIndex(w.plan.preset.findData("quick"))
        assert w.plan.run(block=True) and w.paths.build(block=True)
        w.results.refresh()
        txt = w.results.summary.text()
        assert "Smoothness" in txt and "Peak joint speed" in txt and "Surface speed held" in txt
    finally:
        w.undo_stack.setClean()
        w.close()
