"""Tool changer plans (design 7.7): groups split over tools, the changes in cost and cycle time."""

from pathlib import Path

import pytest

from core.schema import Targets
from doc.changer import plan_with_changer, with_tool
from doc.extras import ChangerSettings
from doc.files import open_project
from doc.plan import PlanRequest

EX = Path(__file__).resolve().parents[1] / "examples"


def _two_groups(doc):
    t = doc.get("targets")
    g = t.groups[0]
    groups = [g.model_copy(update={"name": "left"}), g.model_copy(update={"name": "right"})]
    pts = [p.model_copy(update={"group": "left" if p.p[0] < 0 else "right"}) for p in t.points]
    doc.set("targets", Targets(groups=groups, points=pts))


def test_with_tool_keeps_only_its_groups():
    doc = open_project(EX / "rail_long_part")
    _two_groups(doc)
    d2 = with_tool(doc, "scanner", ["right"])
    assert d2.get("tool").name == "scanner"
    assert {p.group for p in d2.get("targets").points} == {"right"}
    assert doc.get("tool").name == "orbital_sander"  # the original is untouched
    # a group given to a tool of another process takes that process's tolerances (scanner standoff)
    assert d2.get("targets").groups[0].standoff_m == (0.15, 0.25)
    assert with_tool(doc, "orbital_sander", ["left"]).get("targets").groups[0].standoff_m == 0.0


@pytest.mark.slow
def test_two_tools_one_change():
    doc = open_project(EX / "rail_long_part")
    _two_groups(doc)
    doc.set(
        "changer",
        ChangerSettings(
            tools=["scanner"], allowed={"left": ["orbital_sander"], "right": ["scanner"]}, change_s=20
        ),
    )
    out = plan_with_changer(doc, PlanRequest(preset="quick"))
    assert [name for name, _s, _r in out.parts] == ["orbital_sander", "scanner"]
    assert out.assignment == {"left": "orbital_sander", "right": "scanner"}
    assert out.changes == 1 and out.change_time_s >= 20
    parts = sum((s.cycle_s or 0.0) for _n, s, _r in out.parts)
    assert out.cycle_s == pytest.approx(parts + out.change_time_s)
    assert out.cost == pytest.approx(sum(s.cost for _n, s, _r in out.parts))
    assert all(len(s.assignment) > 0 for _n, s, _r in out.parts)  # each tool reaches its points


@pytest.mark.slow
def test_one_tool_is_the_plain_plan():
    doc = open_project(EX / "rail_long_part")
    out = plan_with_changer(doc, PlanRequest(preset="quick"))
    assert len(out.parts) == 1 and out.changes == 0 and out.change_time_s == 0.0
