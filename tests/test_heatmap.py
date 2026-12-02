"""Colour by score: part scores and base placement (phase 14 task 6)."""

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


def test_point_scores_and_colours(planned):
    from doc import heatmap as hm

    d, sol, res = planned
    for what in ("clearance", "manipulability", "limit"):
        s = hm.point_scores(res, what)
        assert s and all(np.isfinite(v) for v in s.values())
    man = hm.point_scores(res, "manipulability")
    assert max(man.values()) == pytest.approx(100.0)
    mesh, rgb = hm.part_colors(d, man, "manipulability")
    assert rgb.shape == (len(mesh.faces), 3) and rgb.dtype == np.uint8
    assert (rgb != np.array(hm.UNSCORED, np.uint8)).any(axis=1).sum() > 0
    assert hm.colour(0) == (220, 40, 40) and hm.colour(1)[1] == 220


def test_base_votes(planned):
    from doc import heatmap as hm

    d, _sol, _res = planned
    v = hm.base_votes(d, step_m=0.25)
    n = len(d.get("targets").points)
    assert v.coverage.shape == (len(v.ys), len(v.xs)) and v.coverage.max() > 0
    rgba = hm.vote_rgba(v, n)
    assert rgba.shape == v.coverage.shape + (4,)
    bx, by = v.best()
    P = np.array([p.p for p in d.get("targets").points])
    Tp = d.T_world_part()
    W = P @ Tp[:3, :3].T + Tp[:3, 3]
    far = np.hypot(W[:, 0] - bx, W[:, 1] - by).min()
    assert far < 2.0  # the best base stands within reach of the part
    assert "Best base position" in hm.vote_text(v, n)


@pytest.mark.gui
def test_viewport_scores(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        w.set_advanced(True)
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        p = w.plan
        p.preset.setCurrentIndex(p.preset.findData("quick"))
        assert p.run(block=True)
        p.score_by.setCurrentIndex(p.score_by.findData("clearance"))
        p.show_cov.setChecked(True)
        assert w.view.coverage_actor is not None
        assert "Clearance" in w.hint.text()
        assert p.base_map(block=True, step_m=0.25)
        assert w.view.floor_map_actor is not None
        p.show_base_map.setChecked(False)
        assert w.view.floor_map_actor is None
    finally:
        w.set_advanced(False)
        w.undo_stack.setClean()
        w.close()
