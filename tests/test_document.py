"""doc.Document (design 6.2): items, hashes, the study dependency graph, models of the items."""

from pathlib import Path

import numpy as np
import pytest

from core.schema import Solution, Station, TargetPoint, Targets, load_project
from core.transforms import pose_to_matrix
from doc.document import ITEMS, Document

EX = Path(__file__).resolve().parents[1] / "examples" / "rail_long_part"


@pytest.fixture
def doc() -> Document:
    return Document(load_project(EX / "project.json"), folder=EX)


def _moved_part(doc, dx=0.1):
    part = doc.get("part")
    xyz = list(part.pose.xyz)
    xyz[0] += dx
    return part.model_copy(update={"pose": part.pose.model_copy(update={"xyz": tuple(xyz)})})


def _plan(label="p1") -> Solution:
    return Solution(label=label, id=label, stations=[Station(xyz=(0.0, 0.0, 0.0))])


def test_items_and_hashes(doc):
    before = {i: doc.item_hash(i) for i in ITEMS}
    assert all(len(h) == 40 for h in before.values())
    doc.set("part", _moved_part(doc))
    after = {i: doc.item_hash(i) for i in ITEMS}
    assert [i for i in ITEMS if before[i] != after[i]] == ["part"]


def test_set_rejects_invalid(doc):
    old, rev = doc.get("targets"), doc.revision
    pt = TargetPoint(id=0, p=(0, 0, 0), n=(0, 0, 1), group="nope")
    bad = Targets.model_construct(groups=[], points=[pt])
    with pytest.raises(ValueError):
        doc.set("targets", bad)
    assert doc.get("targets") == old and doc.revision == rev


def test_listeners_called(doc):
    seen = []
    doc.listeners.append(seen.append)
    doc.set("part", _moved_part(doc))
    assert seen == ["part"]


def test_out_of_date(doc):
    sol = _plan()
    doc.project.results.append(sol)
    doc.record_study(sol)
    assert doc.out_of_date(sol.key) == []
    old = doc.get("part")
    doc.set("part", _moved_part(doc))
    assert doc.out_of_date(sol.key) == ["part"]
    doc.set("part", old)
    assert doc.out_of_date(sol.key) == []


def test_v1_results_flagged(doc):
    sol = _plan()
    doc.project.results.append(sol)
    assert doc.out_of_date(sol.key) == ["v1"]


def test_models(doc):
    assert doc.robot_model().nq == 6
    assert len(doc.part_mesh().faces) > 0
    assert np.allclose(doc.T_world_base(), pose_to_matrix(doc.project.robot.base_pose))
    assert doc.home_q() is not None
    assert doc.carrier().kind == "rail"
    with pytest.raises(FileNotFoundError, match="missing.stl"):
        doc.resolve("missing.stl")
