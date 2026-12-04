"""GitHub #6: changing the part (or moving it), the targets, the robot, the tool or the system clears
the plans in the same undo step; undo brings them back."""

from pathlib import Path

import pytest

from core.schema import Solution, Station, load_project
from doc.commands import SetItem, SetItems
from doc.document import Document

EX = Path(__file__).resolve().parents[1] / "examples" / "rail_long_part"


@pytest.fixture
def doc() -> Document:
    d = Document(load_project(EX / "project.json"), folder=EX)
    d.set("results", [Solution(label="p", id="p", stations=[Station(xyz=(0, 0, 0))])])
    return d


def moved(doc, dx=0.1):
    part = doc.get("part")
    xyz = list(part.pose.xyz)
    xyz[0] += dx
    return part.model_copy(update={"pose": part.pose.model_copy(update={"xyz": tuple(xyz)})})


def test_moving_the_part_clears_plans_and_undo_restores(doc):
    c = SetItem(doc, "part", moved(doc), "Move part")
    c.redo()
    assert doc.get("results") == []
    assert doc.take_note() == "Plans cleared: the part moved."
    assert doc.take_note() == ""
    c.undo()
    assert [s.id for s in doc.get("results")] == ["p"]
    c.redo()
    assert doc.get("results") == []


def test_inputs_clear_and_others_keep(doc):
    sols = doc.get("results")
    robot = doc.get("robot")
    r2 = robot.model_copy(update={"base_pose": robot.base_pose.model_copy(update={"xyz": (0.0, 0.2, 0.0)})})
    c = SetItems(doc, {"robot": r2}, "Move robot")
    c.redo()
    assert doc.get("results") == [] and "robot" in doc.take_note()
    c.undo()
    assert doc.get("results") == sols
    v = doc.get("view")
    SetItem(doc, "view", v.model_copy(update={"frames": {"world": 0.2}}), "frame").redo()
    assert doc.get("results") == sols  # the view is not an input
    SetItem(doc, "part", doc.get("part"), "same").redo()
    assert doc.get("results") == sols  # no change, nothing cleared


def test_new_plans_with_targets_are_kept(doc):
    new = [Solution(label="q", id="q", stations=[Station(xyz=(1, 0, 0))])]
    SetItems(doc, {"results": new, "targets": doc.get("targets")}, "Plan").redo()
    assert [s.id for s in doc.get("results")] == ["q"]
