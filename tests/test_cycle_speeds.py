"""Cycle speeds saved with the project (phase 13 task 1)."""

import shutil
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


def test_defaults_match_core():
    from core.cycle_time import CycleSettings
    from core.schema import Project
    from doc.cycle import cycle_settings
    from doc.document import Document

    assert cycle_settings(Document(Project())) == CycleSettings()


def test_slower_joints_longer_cycle(planned):
    from doc.extras import CycleSpeeds
    from doc.paths import PathSettings, build_paths

    d, sol, res = planned
    fast = build_paths(d, sol, res, PathSettings()).cycle["total"]
    d.set("cycle", CycleSpeeds(joint_speed=0.3, carrier_speed=0.1))
    try:
        slow = build_paths(d, sol, res, PathSettings()).cycle["total"]
    finally:
        d.set("cycle", CycleSpeeds())
    assert slow > fast * 1.2


def test_saved_and_reopened(tmp_path):
    from doc.cycle import cycle_settings
    from doc.extras import CycleSpeeds
    from doc.files import open_project, save_project

    src = tmp_path / "p"
    shutil.copytree(ROOT / "examples" / "rail_long_part", src)
    d = open_project(src)
    d.set("cycle", CycleSpeeds(process_speed=0.05, settle_s=2.5))
    save_project(d)
    d2 = open_project(src)
    cs = cycle_settings(d2)
    assert cs.process_speed == 0.05 and cs.settle_s == 2.5
    with pytest.raises(ValueError):
        d2.set("cycle", CycleSpeeds.model_validate({"joint_speed": 0.0}))
