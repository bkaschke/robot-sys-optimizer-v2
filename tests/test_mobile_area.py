"""GitHub #14: a mobile base is not held to a travel box; the planner's area follows the part
(its outline + the robot's reach), wherever the part is."""

from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _mobile_wing(kind="mobile_lift"):
    from doc.files import open_project
    from doc.system import SystemSettings, make_base

    doc = open_project(ROOT / "examples" / "mandrel_wing_skin")
    doc.set("axis", make_base(kind))
    doc.set("system", SystemSettings(kind=kind))
    return doc


def _world_bounds(doc):
    c = doc.carrier()
    lo, hi = c.bounds[:2, 0], c.bounds[:2, 1]
    T = c.T_frame  # x, y travel are in the base frame
    corners = np.array([[x, y, 0, 1] for x in (lo[0], hi[0]) for y in (lo[1], hi[1])]) @ T.T
    return corners[:, :2].min(axis=0), corners[:, :2].max(axis=0)


def test_mobile_area_covers_the_part():
    from doc.plan import part_footprint

    doc = _mobile_wing()
    fp = part_footprint(doc)
    assert fp[1, 0] - fp[0, 0] > 8.0  # the 8 m skin is longer than the old +-4 m box
    lo, hi = _world_bounds(doc)
    reach = doc.robot_model().spec.reach_m or 2.0
    assert np.all(lo <= fp[0] - reach) and np.all(hi >= fp[1] + reach)


def test_mobile_area_follows_a_moved_part():
    from core.schema import Pose

    doc = _mobile_wing("mobile")
    part = doc.get("part")
    doc.set("part", part.model_copy(update={"pose": Pose(xyz=(12.0, -9.0, 0.0))}))
    from doc.plan import part_footprint

    fp = part_footprint(doc)
    lo, hi = _world_bounds(doc)
    assert np.all(lo <= fp[0]) and np.all(hi >= fp[1])


@pytest.mark.slow
def test_wing_skin_both_ends_reached_by_mobile_lift():
    """The user's setup: wing skin, mobile robot with a lift, sander, quick plan."""
    from doc.plan import PlanRequest, plan

    doc = _mobile_wing()
    out = plan(doc, PlanRequest(preset="quick", max_stations=14))
    assert out.plans, out.status
    best = out.plans[0][0]
    from doc.plan import world_targets

    t = world_targets(doc)
    x = dict(zip(map(int, t.ids), t.P_world[:, 0], strict=True))
    reached = [i for i in x if i not in set(best.unreached)]
    assert any(x[i] < -3.5 for i in reached) and any(x[i] > 3.5 for i in reached)
    assert any(abs(s.carrier["x"]) > 4.0 for s in best.stations)  # past the old +-4 m box


@pytest.mark.slow
def test_issue9_setup_plans_without_error():
    """GitHub #9: wing skin, mobile robot with lift, sander, 100 mm grid on the top, 14 stations. It
    did not crash here (headless, in a worker thread or in the window: the crash log, app.crash_log,
    is there to catch it on the PC where it did); this keeps the setup planning."""
    from doc.plan import PlanRequest
    from doc.plan_fixed import plan_with_z
    from doc.targets import GroupFeature, regenerate

    doc = _mobile_wing("mobile_lift")
    mesh = doc.part_mesh()
    faces = [int(i) for i in np.flatnonzero(mesh.face_normals[:, 2] > 0.3)]
    tg, feats = regenerate(doc, "top", GroupFeature(faces=faces, row_mm=100.0, col_mm=100.0))
    doc.set("targets", tg)
    doc.set("features", feats)
    assert doc.get("tool").name == "orbital_sander" and len(tg.points) > 2000
    out = plan_with_z(doc, PlanRequest(preset="quick", max_stations=14))
    assert out.plans, out.status
    best = out.plans[0][0]
    assert len(best.stations) <= 14 and len(best.assignment) > len(tg.points) // 2
