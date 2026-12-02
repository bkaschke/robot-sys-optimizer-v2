"""Multi-run studies (design 7.5): parts x tools x axis types, run in worker processes."""

import json
from pathlib import Path

import numpy as np
import pytest

from doc import study as st
from doc.files import open_project

ROOT = Path(__file__).resolve().parents[1]
MANDRELS = ROOT / "assets" / "parts" / "mandrels"
SPAR = str(MANDRELS / "spar.stl")
NACELLE = str(MANDRELS / "nacelle.stl")


def test_runs_are_the_product():
    spec = st.StudySpec(parts=[SPAR, NACELLE], tools=["orbital_sander", "scanner"], axes=["rail", "gantry"])
    runs = st.runs(spec)
    assert len(runs) == 8 and [r.index for r in runs] == list(range(8))
    assert (runs[0].part, runs[0].tool, runs[0].axis) == (SPAR, "orbital_sander", "rail")
    assert (runs[1].tool, runs[1].axis) == ("orbital_sander", "gantry")
    assert len({r.key for r in runs}) == 8 and runs[0].key.startswith("000_spar_orbital_sander_rail")
    assert st.estimate_s(spec) > 0


def test_run_doc_rail_and_gantry():
    spec = st.StudySpec(parts=[SPAR], tools=["orbital_sander"], axes=["rail", "gantry"])
    rail, gantry = (st.make_run_doc(spec, r) for r in st.runs(spec))
    m = rail.part_mesh()
    T = rail.T_world_part()
    W = m.vertices @ T[:3, :3].T + T[:3, 3]
    lo, hi = W.min(axis=0), W.max(axis=0)
    assert abs((lo[0] + hi[0]) / 2) < 1e-6  # centred on the travel
    assert lo[1] > rail.get("axis").pose.xyz[1] + 0.3  # beside the rail, clear of it
    tx = rail.get("axis").joints.x
    assert tx[1] - tx[0] >= hi[0] - lo[0] - 1.0  # travel sized to the part
    pts = rail.get("targets").points
    assert len(pts) > 5 and all(np.asarray(p.n)[2] > 0.7 for p in pts)  # upward faces only
    assert rail.get("robot").name == "ur20" and rail.get("tool").name == "orbital_sander"
    assert gantry.get("system").kind == "gantry"
    zb = gantry.T_world_base()[2, 3]
    assert hi[2] + 0.5 < zb < hi[2] + 2.0  # the robot hangs above the part, within reach


def test_failed_run_and_resume(tmp_path, monkeypatch):
    spec = st.StudySpec(parts=[SPAR, str(tmp_path / "missing.stl")], tools=["orbital_sander"], axes=["rail"])
    calls = []

    def fake(spec_d, run_d, folder):
        calls.append(run_d["key"])
        if "missing" in run_d["part"]:
            raise FileNotFoundError("missing.stl not found")
        row = {
            **run_d,
            "stations": 1,
            "reached": 3,
            "total": 3,
            "cycle_s": 10.0,
            "cost": 1.0,
            "seconds": 0.1,
            "error": "",
        }
        Path(folder).mkdir(parents=True, exist_ok=True)
        (Path(folder) / st.RUN_FILE).write_text(json.dumps(row), encoding="utf-8")
        return row

    monkeypatch.setattr(st, "_run_job", fake)
    rows = st.run_study(spec, tmp_path / "s", workers=1)
    assert len(rows) == 2 and rows[0]["error"] == "" and "not found" in rows[1]["error"]
    assert (tmp_path / "s" / st.STUDY_FILE).is_file()
    calls.clear()
    rows = st.run_study(spec, tmp_path / "s", workers=1)  # resume: the finished run is kept
    assert len(calls) == 1 and "missing" in calls[0]
    assert rows[0]["reached"] == 3
    csv = st.table_csv(rows)
    assert csv.splitlines()[0].startswith("run,part,tool,axis") and len(csv.splitlines()) == 3


@pytest.mark.slow
def test_study_in_workers(tmp_path):
    spec = st.StudySpec(
        parts=[SPAR], tools=["orbital_sander", "scanner"], axes=["rail", "gantry"], max_stations=3
    )
    rows = st.run_study(spec, tmp_path / "s", workers=2)
    assert len(rows) == 4
    for r in rows:
        assert r["error"] == "", r["error"]
        assert r["total"] > 0 and r["reached"] > 0
        doc = open_project(tmp_path / "s" / "runs" / r["key"])
        assert doc.get("results") and doc.get("tool").name == r["tool"]
