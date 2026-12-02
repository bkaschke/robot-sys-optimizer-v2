"""Robot systems as DOF lists (design 6.8a): presets equal to the v1 examples, DOFs and when they
may change, range edits, settings saved beside the project."""

import shutil
from pathlib import Path

import pytest

from core.schema import load_project
from doc.files import open_project, save_project
from doc.system import SYSTEMS, SystemSettings, dof_list, infer_settings, make_base, set_range, set_when

EX = Path(__file__).resolve().parents[1] / "examples"
CASES = {  # kind, example, make_base kwargs
    "rail": ("rail_long_part", dict(travel_x=(-3.0, 3.0))),
    "floor_xy": ("floor_xy_rails", dict(travel_x=(-2.8, 2.8), travel_y=(-0.35, 0.35))),
    "gantry": ("gantry_overhead", dict(travel_x=(-2.4, 2.4), travel_y=(-1.4, 1.4))),
    "mobile": ("mobile_amr", dict(travel_x=(-4.0, 4.0), travel_y=(-3.0, 0.5))),
    "mobile_lift": ("mobile_lift", dict(travel_x=(-4.0, 4.0), travel_y=(-3.0, 3.0), lift=(0.0, 1.0))),
}


@pytest.mark.parametrize("kind", list(CASES))
def test_presets_match_v1_examples(kind):
    ex, kw = CASES[kind]
    want = load_project(EX / ex / "project.json").base
    got = make_base(kind, **kw)
    assert got.carrier == want.carrier and got.mode == want.mode
    assert got.joints == want.joints
    assert got.T_mount == want.T_mount
    assert got.axis_length_m == want.axis_length_m
    assert infer_settings(want).kind == kind


def test_dof_names():
    names = {k: [d.name for d in dof_list(make_base(k), SystemSettings(kind=k))] for k in SYSTEMS}
    assert names["static"] == []
    assert names["pedestal"] == ["z"]
    assert names["rail"] == ["x"]
    assert names["floor_xy"] == names["gantry"] == ["x", "y"]
    assert names["mobile"] == ["x", "y", "yaw"]
    assert names["mobile_lift"] == ["x", "y", "yaw", "lift"]
    for k in ("mobile", "mobile_lift"):
        assert "z" not in names[k]  # mobile bases stay on the floor


def test_when():
    b = make_base("mobile_lift")
    integ = {d.name: d.when for d in dof_list(b, SystemSettings(kind="mobile_lift", lift="integrated"))}
    sep = {d.name: d.when for d in dof_list(b, SystemSettings(kind="mobile_lift", lift="separate"))}
    assert integ["lift"] == "motion" and sep["lift"] == "station"
    assert integ["x"] == integ["yaw"] == "station"
    ped = dof_list(make_base("pedestal", height=0.6), SystemSettings(kind="pedestal", z_range=(0.4, 0.9)))
    assert ped[0].when == "fixed" and (ped[0].lo, ped[0].hi) == (0.4, 0.9)
    s = set_when(SystemSettings(kind="rail"), "x", "motion")  # a coordinated rail
    assert {d.name: d.when for d in dof_list(make_base("rail"), s)}["x"] == "motion"
    with pytest.raises(ValueError):
        set_when(SystemSettings(kind="mobile"), "yaw", "motion")


def test_set_range():
    b, s = make_base("rail"), SystemSettings(kind="rail")
    b2, s2 = set_range(b, s, "x", -2.0, 2.0)
    assert b2.joints.x == (-2.0, 2.0)
    b3, _ = set_range(make_base("mobile"), SystemSettings(kind="mobile"), "yaw", -90, 90)
    assert b3.joints.yaw_deg == (-90.0, 90.0)
    _, s4 = set_range(make_base("pedestal"), SystemSettings(kind="pedestal"), "z", 0.5, 1.0)
    assert s4.z_range == (0.5, 1.0)
    for lo, hi in ((3.0, 1.0), (float("nan"), 1.0)):
        with pytest.raises(ValueError):
            set_range(b, s, "x", lo, hi)
    with pytest.raises(ValueError):
        set_range(b, s, "yaw", 0, 1)  # a rail has no yaw
    assert b.joints.x == (-3.0, 3.0)


def test_system_saved(tmp_path):
    work = tmp_path / "p"
    shutil.copytree(EX / "rail_long_part", work)
    doc = open_project(work)
    assert doc.get("system").kind == "rail"  # inferred (v1 project)
    doc.set("system", SystemSettings(kind="rail", z_range=(0.5, 0.9)))
    save_project(doc)
    back = open_project(work)
    assert back.get("system").z_range == (0.5, 0.9)
