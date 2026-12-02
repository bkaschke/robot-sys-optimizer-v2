"""Fixed-for-the-job DOFs (mount Z searched in its range) and differential-drive travel (6.8a)."""

from pathlib import Path

import numpy as np
import pytest

from core.transforms import pose_to_matrix
from doc.files import open_project
from doc.plan import PlanRequest
from doc.plan_fixed import plan_with_z, z_values
from doc.system import DiffDriveCarrier, SystemSettings, apply_z, make_base

EX = Path(__file__).resolve().parents[1] / "examples"


def test_z_values():
    doc = open_project(EX / "rail_long_part")
    assert z_values(doc) == [pytest.approx(0.7)]  # no range: the current mount height
    doc.set("system", SystemSettings(kind="rail", z_range=(0.5, 0.9)))
    assert z_values(doc) == pytest.approx([0.5, 0.6, 0.7, 0.8, 0.9])
    doc.set("system", SystemSettings(kind="rail", z_range=(0.6, 0.6)))
    assert z_values(doc) == [pytest.approx(0.6)]


def test_apply_z():
    doc = open_project(EX / "rail_long_part")
    base, robot = apply_z(doc.get("axis"), doc.get("robot"), doc.get("system"), 1.0)
    assert base.T_mount.xyz[2] == pytest.approx(1.0)
    assert pose_to_matrix(robot.base_pose)[2, 3] == pytest.approx(1.0)  # still on the carriage
    from core.schema import Robot

    r = Robot(name="ur20")
    b2, r2 = apply_z(make_base("pedestal", height=0.7), r, SystemSettings(kind="pedestal"), 0.9)
    assert r2.base_pose.xyz[2] == pytest.approx(0.9) and b2.T_mount.xyz[2] == pytest.approx(0.9)
    with pytest.raises(ValueError):
        apply_z(make_base("mobile"), r, SystemSettings(kind="mobile"), 0.9)


def test_diff_drive_travel():
    from core.carrier import Carrier

    base = make_base("mobile")
    omni, diff = Carrier(base), DiffDriveCarrier(base)
    rng = np.random.default_rng(0)
    for _ in range(100):
        a = {"x": rng.uniform(-3, 3), "y": rng.uniform(-3, 3), "yaw": rng.uniform(-np.pi, np.pi)}
        b = {"x": rng.uniform(-3, 3), "y": rng.uniform(-3, 3), "yaw": rng.uniform(-np.pi, np.pi)}
        assert diff.travel(a, b) >= omni.travel(a, b) - 1e-12
    a, b = {"x": 0.0, "y": 0.0, "yaw": 0.5}, {"x": np.cos(0.5) * 2, "y": np.sin(0.5) * 2, "yaw": 0.5}
    assert diff.travel(a, b) == pytest.approx(omni.travel(a, b))
    doc = open_project(EX / "mobile_amr")
    assert not isinstance(doc.carrier(), DiffDriveCarrier)
    doc.set("system", doc.get("system").model_copy(update={"drive": "diff"}))
    assert isinstance(doc.carrier(), DiffDriveCarrier)


def test_plan_with_z_rail():
    doc = open_project(EX / "rail_long_part")
    doc.set("system", SystemSettings(kind="rail", z_range=(0.5, 1.1)))
    out = plan_with_z(doc, PlanRequest(preset="quick"), n=3)
    assert out.plans
    sol = out.plans[0][0]
    z = float(sol.provenance["mount z"])
    assert 0.5 - 1e-9 <= z <= 1.1 + 1e-9
    assert out.costs  # cost per tried height
    assert sol.cost <= min(out.costs.values()) + 1e-9
