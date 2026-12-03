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


def _moves(text: str, key: str) -> list[str]:
    """Program lines starting with ``key`` (after a FANUC line number)."""
    out = []
    for ln in text.splitlines():
        s = ln.strip()
        head, _, rest = s.partition(":")
        s = rest.strip() if head.isdigit() else s
        if s.startswith(key):
            out.append(s)
    return out


def test_blending_and_project_speeds(built, tmp_path):
    """Review round 2026-12-02: moves within a run blend (UR r, FANUC CNT, ABB zone) by the project's
    blend radius; the last move before a joint move, a carrier move or the end stops exactly. The
    programs use the project's speeds."""
    import re

    doc, out = built
    doc = copy.deepcopy(doc)
    assert doc.get("cycle").blend_m == pytest.approx(0.005)
    doc.set("cycle", doc.get("cycle").model_copy(update={"process_speed": 0.2}))
    import numpy as np

    from core.robot_program import blends, steps
    from doc.cycle import cycle_settings

    st, _frames, coord = steps(out.plan, doc.carrier(), doc.T_world_part())
    cs = cycle_settings(doc)
    r = blends(st, cs, coord)
    assert sum(x > 0 for x in r) > len(st) // 3
    for k, (s, x) in enumerate(zip(st, r, strict=True)):
        if x == 0:
            continue
        nxt = st[k + 1]
        assert s.kind == nxt.kind == "lin" and s.src == nxt.src == ""  # surface moves only
        gap = np.linalg.norm(np.asarray(s.T)[:3, 3] - np.asarray(nxt.T)[:3, 3])
        assert x <= 0.005 + 1e-12 and x <= 0.4 * gap + 1e-12  # within the point spacing
    assert r[-1] == 0
    ur = export_program(doc, out, "urscript", tmp_path).read_text(encoding="utf-8")
    assert any("v=0.200" in m for m in _moves(ur, "movel("))
    assert ur.count(", r=") == sum(x > 0 for x in r)
    assert "r=" not in _moves(ur, "move")[-1]
    fanuc = export_program(doc, out, "fanuc", tmp_path).read_text(encoding="utf-8")
    lin = _moves(fanuc, "L P[")
    assert sum("CNT" in m for m in lin) == sum(x > 0 for x in r) and "FINE" in lin[-1]
    rapid = export_program(doc, out, "rapid", tmp_path).read_text(encoding="utf-8")
    ml = _moves(rapid, "MoveL")
    assert any(", z" in m for m in ml) and ", fine," in ml[-1]

    doc.set("cycle", doc.get("cycle").model_copy(update={"blend_m": 0.0}))
    ur0 = export_program(doc, out, "urscript", tmp_path).read_text(encoding="utf-8")
    assert not re.search(r"r=0\.0*[1-9]", ur0)
    assert "CNT" not in export_program(doc, out, "fanuc", tmp_path).read_text(encoding="utf-8")
    assert not any(
        ", z" in m
        for m in _moves(export_program(doc, out, "rapid", tmp_path).read_text(encoding="utf-8"), "Move")
    )
