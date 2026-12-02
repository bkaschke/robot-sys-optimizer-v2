"""Mandrel example projects (design section 10): each opens, with its STEP part and targets."""

from pathlib import Path

import pytest

from doc.files import open_project

ROOT = Path(__file__).resolve().parents[1]
KINDS = {"mandrel_wing_skin": "gantry", "mandrel_fuselage_panel": "gantry", "mandrel_spar": "rail"}
KINDS["mandrel_nacelle"] = "mobile"


@pytest.mark.parametrize("name", sorted(KINDS))
def test_example_opens(name):
    folder = ROOT / "examples" / name
    doc = open_project(folder)
    part = doc.project.part
    assert part.mesh.lower().endswith(".step") and not Path(part.mesh).is_absolute()
    assert doc.resolve(part.mesh).is_relative_to(folder.resolve())
    assert len(doc.get("targets").points) > 10
    assert doc.get("system").kind == KINDS[name]
    assert doc.get("robot") is not None and doc.get("tool") is not None
    assert (folder / "README.txt").read_text(encoding="utf-8").strip()


@pytest.mark.slow
def test_spar_plans():
    from doc.plan import PlanRequest, plan

    doc = open_project(ROOT / "examples" / "mandrel_spar")
    out = plan(doc, PlanRequest(preset="quick"))
    sol = out.plans[0][0]
    assert len(sol.assignment) == len(doc.get("targets").points)
