"""Quote steps (design 7.2): each step done or the missing thing in words; process presets."""

from pathlib import Path

from core.schema import Project
from doc.document import Document
from doc.files import open_project
from doc.quote import STEPS, apply_process, first_missing, steps

EX = Path(__file__).resolve().parents[1] / "examples"


def test_new_document():
    m = first_missing(Document(Project()))
    assert m.step == "part" and "part" in m.missing.lower()
    assert [s.step for s in steps(Document(Project()))] == list(STEPS)


def test_rail_example():
    doc = open_project(EX / "rail_long_part")
    st = {s.step: s for s in steps(doc)}
    assert st["part"].done and st["surfaces"].done and st["equipment"].done
    assert not st["run"].done and st["run"].missing
    assert first_missing(doc).step == "run"


def test_apply_process_keeps_points():
    doc = open_project(EX / "rail_long_part")
    t = doc.get("targets")
    t2 = apply_process(t, "top", "sanding")
    assert t2.points == t.points
    g = next(g for g in t2.groups if g.name == "top")
    assert g.tilt_deg == 10.0
    t3 = apply_process(t, "top", "scanning")
    assert next(g for g in t3.groups if g.name == "top").standoff_m == (0.15, 0.25)
