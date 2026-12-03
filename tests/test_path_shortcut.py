"""Joint-move shortcutting over the joint samples between two surface runs of a stop (review round
2026-12-02): waypoints are dropped where a straight joint move is clear; the tool's back-off at the
ends is kept; runs with a collision flagged, carrier moves and other stops are left alone."""

from pathlib import Path

import numpy as np
import pytest

from core.path_shortcut import shortcut_joint_moves
from core.path_types import PathPlan, PathSample, StationPath


def _fk(q, _tcp):
    T = np.eye(4)
    T[:3, 3] = (q[0], q[1], 0.0)  # the "TCP" is the first two joints, in m
    return T


def _plan(zig: bool = True, issue: str = ""):
    S = [PathSample(0, 0, 1, 1, 0.0, _fk(np.zeros(6), "t"), "t", np.zeros(6))]
    q = np.zeros(6)
    for i in range(1, 41):  # back off 20 mm along joint 1, then a zig-zag, then 20 mm in
        q = q.copy()
        if i <= 4:
            q[1] += 0.005
        elif i > 36:
            q[1] -= 0.005
        else:
            q[0] += 0.05
            q[2] = 0.3 * (1 if (i // 4) % 2 else -1) if zig else 0.0
        S.append(PathSample(0, 0, 1, 2, i / 40, _fk(q, "t"), "t", q, issue if i == 20 else "", kind="home"))
    S.append(PathSample(0, 0, 2, 2, 0.0, _fk(q, "t"), "t", q.copy()))
    return PathPlan([StationPath(0, np.eye(4), {}, S)], 0.02)


def _length(plan):
    Q = np.array([s.q for s in plan.samples])
    return float(np.abs(np.diff(Q, axis=0)).sum())


def test_zigzag_straightened_ends_kept():
    plan = _plan()
    before = _length(plan)
    ends = [s.q.copy() for s in plan.samples[:3]] + [s.q.copy() for s in plan.samples[-3:]]
    st = shortcut_joint_moves(plan, lambda k, tcp: lambda q: False, _fk, np.radians(3.0), protect=0.012)
    assert st["runs"] == 1 and st["saved_rad"] > 0
    assert _length(plan) < 0.8 * before
    S = plan.samples
    assert all(s.kind == "home" for s in S[1:-1]) and S[0].kind == S[-1].kind == ""
    kept = [s.q for s in S[:3]] + [s.q for s in S[-3:]]
    assert all(np.allclose(a, b) for a, b in zip(ends, kept, strict=True))  # the back-off stays
    assert np.allclose(S[-2].q, S[-1].q)  # still arrives at the next surface pose
    assert all(0 < s.s <= 1 for s in S[1:-1])


def test_blocked_and_flagged_left_alone():
    plan = _plan()
    before = [s.q.copy() for s in plan.samples]
    free = [s.q for s in plan.samples]  # only the planned samples are clear: no shortcut is

    def hit(q):
        return not any(np.allclose(q, f) for f in free)

    shortcut_joint_moves(plan, lambda k, tcp: hit, _fk, np.radians(3.0))
    assert all(np.allclose(a, s.q) for a, s in zip(before, plan.samples, strict=True))  # nothing clear
    plan = _plan(issue="collision")
    n = len(plan.samples)
    assert shortcut_joint_moves(plan, lambda k, tcp: lambda q: False, _fk, np.radians(3.0))["runs"] == 0
    assert len(plan.samples) == n


@pytest.mark.slow
def test_built_paths_shorter_joint_moves():
    from doc.files import open_project
    from doc.paths import PathSettings, build_paths
    from doc.plan import PlanRequest, plan

    d = open_project(Path(__file__).resolve().parents[1] / "examples" / "mobile_lift")
    sol, res = plan(d, PlanRequest(preset="quick")).plans[0]
    off = build_paths(d, sol, res, PathSettings(shortcut=False))
    on = build_paths(d, sol, res, PathSettings())
    assert on.cycle["joint"] < off.cycle["joint"]
    assert on.plan.counts()["collision"] <= off.plan.counts()["collision"]
