"""Controller feedback (design 7.9): reach test programs, the result CSV, overrides, re-plan."""

import csv
from pathlib import Path

import pytest

from doc.feedback import disagreements, reach_test, read_feedback, replan_with_feedback
from doc.files import open_project
from doc.plan import PlanRequest, plan

EX = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture(scope="module")
def planned():
    doc = open_project(EX / "rail_long_part")
    sol, res = plan(doc, PlanRequest(preset="quick")).plans[0]
    return doc, sol, res


def _write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["station", "target", "reached", "reason"])
        w.writerows(rows)
    return path


def test_reach_test_programs_and_template(planned, tmp_path):
    doc, sol, res = planned
    files = reach_test(doc, sol, res, "urscript", tmp_path)
    progs = [f for f in files if f.suffix == ".script"]
    assert len(progs) == len(sol.stations)
    for k, f in enumerate(progs):
        n = sum(1 for s in sol.assignment.values() if s == k)
        assert f.read_text(encoding="utf-8").count("movel(") == n
    tpl = next(f for f in files if f.suffix == ".csv")
    rows = list(csv.DictReader(tpl.open(encoding="utf-8")))
    assert len(rows) == len(sol.assignment) and all(r["reached"] == "" for r in rows)


def test_import_and_replan(planned, tmp_path):
    doc, sol, res = planned
    at0 = sorted(p for p, s in sol.assignment.items() if s == 0)[:3]
    rows = [(1, p, 0, "joint limit") for p in at0] + [(1, 999, 1, "")]
    rows += [(1, p, 1, "") for p in sorted(p for p, s in sol.assignment.items() if s == 0)[3:5]]
    fb, problems = read_feedback(_write(tmp_path / "r.csv", rows), doc, sol)
    assert len(problems) == 1 and "999" in problems[0]
    assert {r.target for r in disagreements(sol, fb)} == set(at0)
    new, _res = replan_with_feedback(doc, sol, res, fb, PlanRequest(preset="quick"))
    assert all(new.assignment.get(p) != 0 for p in at0)
    assert len(new.assignment) == len(doc.get("targets").points)
    assert new.stations[0] == sol.stations[0] and new.stations[1] == sol.stations[1]  # kept


def test_nothing_refused_keeps_the_plan(planned, tmp_path):
    doc, sol, res = planned
    rows = [(s + 1, p, 1, "") for p, s in sol.assignment.items()]
    fb, problems = read_feedback(_write(tmp_path / "ok.csv", rows), doc, sol)
    assert not problems and not disagreements(sol, fb)
    new, _ = replan_with_feedback(doc, sol, res, fb, PlanRequest(preset="quick"))
    assert new.stations == sol.stations and new.assignment == sol.assignment
