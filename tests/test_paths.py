"""Path build (design phase 7): the same paths and cycle time as v1 (bench/v1_paths.json)."""

import json
from pathlib import Path

import pytest

from doc.files import open_project
from doc.paths import PathSettings, build_paths, why_not_paths
from doc.plan import PlanRequest, plan

ROOT = Path(__file__).resolve().parents[1]
V1 = json.loads((ROOT / "bench" / "v1_paths.json").read_text(encoding="utf-8"))


def test_why_not_paths():
    doc = open_project(ROOT / "examples" / "rail_long_part")
    assert "re-run" in why_not_paths(doc, object(), None)
    assert "planner" in why_not_paths(doc, None, None).lower()
    with pytest.raises(ValueError, match="re-run"):
        build_paths(doc, object(), {})


@pytest.mark.slow
@pytest.mark.parametrize("name", sorted(V1))
def test_parity_with_v1(name):
    ref = V1[name]
    doc = open_project(ROOT / "examples" / name)
    # v1 timed process moves time-optimally (constant surface speed came in the 2026-12-02 round)
    doc.set("cycle", doc.get("cycle").model_copy(update={"constant_process": False}))
    sol, res = plan(doc, PlanRequest(preset="quick")).plans[0]
    assert len(sol.stations) == ref["stations"]
    out = build_paths(doc, sol, res, PathSettings(shortcut=False))  # v1 had no shortcut pass
    n = len(out.plan.samples)
    assert n == pytest.approx(ref["samples"], rel=0.02)
    assert {k: v for k, v in out.plan.counts().items() if v} == ref["counts"]
    assert out.cycle["total"] == pytest.approx(ref["cycle"]["total"], rel=0.02)
    assert len(out.times) == n and out.key == sol.key
