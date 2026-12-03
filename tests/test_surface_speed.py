"""Constant surface speed (review round 2026-12-02): process runs move at the process speed (ramps at
the run's ends only); where a joint cannot follow, that segment slows and is reported. Transits
stay time-optimal."""

from types import SimpleNamespace

import numpy as np
import pytest

from core.cycle_time import CycleSettings, _run_times, process_speed_profile


def _run(n=101, step=0.002, wiggle=0.0, fast_at=None):
    S = []
    for i in range(n):
        T = np.eye(4)
        T[:3, 3] = (i * step, 0.002 * np.sin(i * 0.7) * wiggle, 0.0)  # a zig-zag when wiggle > 0
        q = np.array([0.001 * i, -1.5, 1.0, 0.0, 1.57, 0.0])
        if fast_at is not None and i > fast_at:
            q[5] += 0.5  # a wrist jump: 0.5 rad over one 2 mm segment
        S.append(SimpleNamespace(q=q, T_part_tcp=T, carrier=None, kind=""))
    return S


def _speeds(S, t):
    P = np.array([s.T_part_tcp[:3, 3] for s in S])
    return np.linalg.norm(np.diff(P, axis=0), axis=1) / np.diff(t)


def test_constant_speed_on_a_zigzag():
    cs = CycleSettings(process_speed=0.1)
    S = _run(wiggle=1.0)
    v = _speeds(S, _run_times("process", S, cs, None))
    mid = v[20:-20]  # past the ramps (0.1 m/s at 1.2 m/s^2: 4 mm)
    assert np.allclose(mid, 0.1, rtol=1e-6)
    topp = _speeds(
        S, _run_times("process", S, CycleSettings(process_speed=0.1, constant_process=False), None)
    )
    assert np.ptp(topp[20:-20]) > 1e-3  # the time-optimal timing varies along the zig-zag


def test_slows_only_where_a_joint_cannot_follow():
    cs = CycleSettings(process_speed=0.1, joint_speed=1.0)
    S = _run(fast_at=50)
    t = _run_times("process", S, cs, None)
    v = _speeds(S, t)
    dq = np.abs(np.diff([s.q for s in S], axis=0)).max(axis=1) / np.diff(t)
    assert dq.max() <= 1.0 + 1e-9
    assert v[50] < 0.1 * 0.5 and np.allclose(np.delete(v, 50)[20:-20], 0.1, rtol=1e-6)
    prof = process_speed_profile(S, t, cs)
    assert prof["held"] == pytest.approx(1 - 1 / 100, abs=0.01)  # share of the length at speed
    assert prof["dips"] == 1


@pytest.mark.slow
def test_built_paths_hold_the_process_speed():
    from pathlib import Path

    from doc.files import open_project
    from doc.paths import build_paths, surface_speed
    from doc.plan import PlanRequest, plan

    d = open_project(Path(__file__).resolve().parents[1] / "examples" / "rail_long_part")
    sol, res = plan(d, PlanRequest(preset="quick")).plans[0]
    out = build_paths(d, sol, res)
    s = surface_speed(d, out)
    assert 0.9 <= s["held"] <= 1.0 and s["min"] > 0
