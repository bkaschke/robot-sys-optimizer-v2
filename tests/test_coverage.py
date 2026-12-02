"""Coverage on the part (user, 2026-12-02)."""

from pathlib import Path

import numpy as np
import pytest
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def planned():
    from doc.files import open_project
    from doc.plan import PlanRequest, plan

    d = open_project(ROOT / "examples" / "rail_long_part")
    sol, res = plan(d, PlanRequest(preset="quick")).plans[0]
    return d, sol, res


@pytest.fixture(scope="module")
def built(planned):
    from doc.paths import PathSettings, build_paths

    d, sol, res = planned
    return build_paths(d, sol, res, PathSettings())


def test_from_targets_paints_nearest_stop(planned):
    from doc.coverage import _spacing, from_targets

    d, sol, res = planned
    cov = from_targets(d, sol, res)
    painted = cov.stop >= 0
    assert painted.sum() > 0 and cov.stops() <= set(range(len(sol.stations)))
    by_id = {p.id: p for p in d.get("targets").points}
    ids = [int(i) for i in sol.assignment if int(i) in by_id]
    P = np.array([by_id[i].p for i in ids])
    S = np.array([sol.assignment[i] for i in ids])
    C = cov.mesh.triangles_center[painted]
    dist, j = cKDTree(P).query(C)
    assert (dist <= 1.5 * _spacing(d) + 1e-9).all()
    assert (S[j] == cov.stop[painted]).mean() > 0.95  # nearest target's stop (ties aside)


def test_back_faces_stay_clear(planned):
    from doc.coverage import from_targets

    d, sol, res = planned
    cov = from_targets(d, sol, res)
    by_id = {p.id: p for p in d.get("targets").points}
    N = np.array([by_id[int(i)].n for i in sol.assignment if int(i) in by_id])
    up = N.mean(axis=0) / np.linalg.norm(N.mean(axis=0))
    away = cov.mesh.face_normals @ up < -0.5
    assert away.sum() > 0 and (cov.stop[away] < 0).all()


def test_from_paths_stripe(planned, built):
    from doc.coverage import _spacing, from_paths, stripe_width

    d, sol, res = planned
    assert stripe_width(d, built) == pytest.approx(_spacing(d))  # no scan width set
    cov = from_paths(d, built, width_m=0.02)
    painted = cov.stop >= 0
    assert painted.sum() > 0
    by_id = {p.id: p for p in d.get("targets").points}
    proc = [s for s in built.plan.samples if not s.kind]
    P = np.array([by_id[s.a].p for s in proc] + [by_id[s.b].p for s in proc])
    # every painted triangle lies within the stripe of some process segment end / interior
    dist, _ = cKDTree(P).query(cov.mesh.triangles_center[painted])
    assert dist.max() < 0.02 / 2 + np.max(np.linalg.norm(np.diff(P, axis=0), axis=1))
    wide = from_paths(d, built, width_m=0.06)
    assert wide.mesh.area_faces[wide.stop >= 0].sum() > cov.mesh.area_faces[painted].sum()


def test_shades_per_config(planned):
    from doc.coverage import face_colors, from_targets, shade_rgb

    d, sol, res = planned
    fake = {}
    for pid, r in res.items():
        fake[pid] = (
            r.model_copy(update={"config": "up" if pid % 2 else "down"}) if hasattr(r, "model_copy") else r
        )
    if not hasattr(next(iter(res.values())), "model_copy"):
        import dataclasses

        fake = {pid: dataclasses.replace(r, config="up" if pid % 2 else "down") for pid, r in res.items()}
    cov = from_targets(d, sol, fake)
    s = next(iter(cov.stops()))
    assert set(np.unique(cov.shade[cov.stop == s])) == {0, 1}
    rgb = face_colors(cov, ["#0090ff"] * len(sol.stations))
    assert rgb.dtype == np.uint8 and rgb.shape == (len(cov.stop), 3)
    assert not np.array_equal(shade_rgb("#0090ff", 0), shade_rgb("#0090ff", 1))
    assert (rgb[cov.stop < 0] == shade_rgb("#d9d9d9", 0)).all()


@pytest.mark.gui
def test_viewport_coverage_overlay(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        p = w.plan
        p.preset.setCurrentIndex(p.preset.findData("quick"))
        assert p.run(block=True)
        p.show_cov.setChecked(True)
        a = w.view.coverage_actor
        assert a is not None and a.GetVisibility() and not w.view.part_actor.GetVisibility()
        assert w.paths.build(block=True) and w.paths.out is not None
        assert w.view.coverage_actor is not a  # redrawn along the tool path
        assert w.view.coverage_actor.GetVisibility()  # still shown after a redraw
        v = w.view
        v.set_visible("part", False)
        assert not v.coverage_actor.GetVisibility() and not v.part_actor.GetVisibility()
        v.set_visible("part", True)
        assert v.coverage_actor.GetVisibility() and not v.part_actor.GetVisibility()
        v.set_isolated(True)
        assert not v.coverage_actor.GetVisibility()
        v.set_isolated(False)
        assert v.coverage_actor.GetVisibility() and not v.part_actor.GetVisibility()
        p.show_plan(99)  # no such plan: overlay goes
        assert w.view.coverage_actor is None and w.view.part_actor.GetVisibility()
        p.show_plan(0)
        assert w.view.coverage_actor is not None
        p.show_cov.setChecked(False)
        assert w.view.coverage_actor is None
    finally:
        w.undo_stack.setClean()
        w.close()
