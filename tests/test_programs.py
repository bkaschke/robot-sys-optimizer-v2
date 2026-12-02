"""Robot programs and the cycle table (design 7.3, phase 7): same programs as v1."""

import copy
import json
from pathlib import Path

import pytest

from doc.files import open_project
from doc.paths import build_paths
from doc.plan import PlanRequest, plan
from doc.programs import cycle_csv, cycle_table, export_program, program_format

ROOT = Path(__file__).resolve().parents[1]
V1 = json.loads((ROOT / "bench" / "v1_paths.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def built():
    doc = open_project(ROOT / "examples" / "rail_long_part")
    sol, res = plan(doc, PlanRequest(preset="quick")).plans[0]
    return doc, build_paths(doc, sol, res)


def test_three_formats(built, tmp_path):
    doc, out = built
    assert program_format(doc) == "urscript"  # a UR20
    ur = export_program(doc, out, "urscript", tmp_path).read_text(encoding="utf-8")
    assert ur.count("movel(") == V1["rail_long_part"]["movel"]
    n = len(out.plan.stations)
    fanuc = export_program(doc, out, "fanuc", tmp_path).read_text(encoding="utf-8")
    assert all(f"UFRAME_NUM={k + 1}" in fanuc for k in range(n))
    rapid = export_program(doc, out, "rapid", tmp_path).read_text(encoding="utf-8")
    assert all(f"rso_wobj{k + 1} :=" in rapid for k in range(n))
    assert {p.suffix for p in tmp_path.iterdir()} == {".script", ".ls", ".mod"}


def test_cycle_table(built):
    doc, out = built
    rows = cycle_table(doc, out)
    assert len(rows) == len(out.plan.stations) + 1 and rows[-1]["stop"] == "total"
    stops = sum(r["total"] for r in rows[:-1])
    assert stops == pytest.approx(out.cycle["total"], rel=0.01)
    csv = cycle_csv(rows)
    lines = csv.strip().splitlines()
    assert lines[0].startswith("stop,") and len(lines) == len(rows) + 1


def test_two_tcps_refused(built, tmp_path):
    doc, out = built
    o2 = copy.copy(out)
    o2.plan = copy.deepcopy(out.plan)
    o2.plan.stations[0].samples[0].tcp = "other_tcp"
    with pytest.raises(ValueError, match="TCPs"):
        export_program(doc, o2, "urscript", tmp_path)
