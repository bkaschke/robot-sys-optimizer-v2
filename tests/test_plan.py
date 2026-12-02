"""The one planner, headless (design 6.8a): presets, missing inputs, cancel, v1 parity."""

import csv
from pathlib import Path

import numpy as np
import pytest

from core.schema import Project
from doc.document import Document
from doc.files import open_project
from doc.plan import PlanRequest, plan, why_not

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"


def test_why_not():
    assert "robot" in why_not(Document(Project())).lower()
    assert why_not(open_project(EX / "rail_long_part")) is None
    with pytest.raises(ValueError, match="robot"):
        plan(Document(Project()), PlanRequest(preset="quick"))


def test_quick_rail():
    doc = open_project(EX / "rail_long_part")
    before = doc.project.model_dump_json()
    out = plan(doc, PlanRequest(preset="quick"))
    assert out.plans and out.seconds > 0
    ids = {p.id for p in doc.get("targets").points}
    lo, hi = doc.get("axis").joints.x
    for sol, _res in out.plans:
        assert set(sol.assignment) | set(sol.unreached) | set(sol.unfit) == ids
        for st in sol.stations:
            assert lo - 1e-6 <= st.carrier["s"] <= hi + 1e-6
    assert doc.project.model_dump_json() == before  # planning never edits the document


def test_check_current_base():
    doc = open_project(EX / "rail_long_part")
    out = plan(doc, PlanRequest(preset="check"))
    (sol, res) = out.plans[0]
    assert len(sol.stations) == 1
    assert np.allclose(sol.stations[0].xyz, doc.T_world_base()[:3, 3])
    assert len(res) == len(doc.get("targets").points)


def test_cancel():
    doc = open_project(EX / "rail_long_part")
    out = plan(doc, PlanRequest(preset="quick"), cancelled=lambda: True)
    assert out.plans == [] and "cancel" in out.status.lower()


def _baseline() -> dict:
    with open(ROOT / "bench" / "baseline_v1.csv", encoding="utf-8") as f:
        return {r["example"]: r for r in csv.DictReader(f)}


@pytest.mark.slow
@pytest.mark.parametrize("name", ["rail_long_part", "mobile_amr"])
def test_matches_v1(name):
    want = _baseline()[name]
    out = plan(open_project(EX / name), PlanRequest(preset="thorough"))
    assert len(out.plans) == int(want["results"])
    assert out.plans[0][0].cost == pytest.approx(float(want["best_cost"]), rel=0.02)
