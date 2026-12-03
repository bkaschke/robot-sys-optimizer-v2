"""Joint-move shortcutting across a whole transit (review round 2026-12-02).

Each joint move of core.paths is planned and smoothed on its own (straight, one joint group at a
time, or RRT-connect + shortcut, then CHOMP in core.traj_opt). Between two surface runs of a stop
the arm often makes several in a row: the tool's back-off, a staged move, a configuration change,
the approach. This pass takes every run of consecutive joint samples (kind "home") of a stop and
drops waypoints wherever a straight joint move between two of them is collision-free (checked every
``step`` of the largest joint), first trying the run's ends directly. The tool's back-off at both
ends (the samples within ``protect`` m of the end TCP positions) is kept as it is, so the tool still
leaves and meets the surface along its axis. Runs with a sample flagged (collision, ...) or a
carrier value that changes along them are left alone, and nothing crosses to another stop.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from core.joint_plan import _edge_ok, densify, shortcut
from core.path_types import PathPlan, PathSample

WEIGHTS = np.array([1.0, 1.0, 1.0, 0.5, 0.5, 0.5])  # as core.traj_opt: wrist joints move cheaply


def _length(Q: list[np.ndarray]) -> float:
    if len(Q) < 2:
        return 0.0
    D = np.abs(np.diff(np.asarray(Q, float), axis=0))
    w = np.ones(D.shape[1])
    w[: min(len(WEIGHTS), D.shape[1])] = WEIGHTS[: D.shape[1]]
    return float((D * w).sum())


def _runs(samples: list[PathSample]) -> list[tuple[int, int]]:
    """(first, last) index of each run of joint samples that has a sample before it."""
    out, i, n = [], 1, len(samples)
    while i < n:
        if samples[i].kind != "home":
            i += 1
            continue
        j = i
        while j + 1 < n and samples[j + 1].kind == "home":
            j += 1
        out.append((i, j))
        i = j + 1
    return out


def shortcut_joint_moves(
    plan: PathPlan,
    hit_at: Callable[[int, str], Callable[[np.ndarray], bool]],
    fk_pose: Callable[[np.ndarray, str], np.ndarray],
    step: float,
    protect: float = 0.01,
    seed: int = 0,
) -> dict:
    """Shorten the joint runs of ``plan`` in place. ``hit_at(k)``: the collision test of stop
    index k with TCP ``tcp`` (its base set); ``fk_pose(q, tcp)``: the TCP pose in the part frame. Returns
    {"runs": runs shortened, "saved_rad": weighted joint length saved}."""
    rng = np.random.default_rng(seed)
    stats = {"runs": 0, "saved_rad": 0.0}
    for k, st in enumerate(plan.stations):
        S = st.samples
        for i0, i1 in reversed(_runs(S)):  # from the end: indices before stay valid
            run = S[i0 : i1 + 1]
            prev = S[i0 - 1]
            if prev.q is None or any(s.q is None or s.issue for s in run):
                continue
            if any(s.carrier != prev.carrier or s.T_world_base is not None for s in run):
                continue
            if len({(s.tcp) for s in run}) > 1:
                continue
            Q = [np.asarray(prev.q, float)] + [np.asarray(s.q, float) for s in run]
            P = [np.asarray(s.T_part_tcp, float)[:3, 3] for s in [prev, *run]]
            a = 0
            while a + 1 < len(Q) and np.linalg.norm(P[a + 1] - P[0]) < protect:
                a += 1
            b = len(Q) - 1
            while b - 1 > a and np.linalg.norm(P[b - 1] - P[-1]) < protect:
                b -= 1
            if b - a < 2:
                continue
            hit = hit_at(k, run[0].tcp)
            mid = Q[a : b + 1]
            if _edge_ok(hit, mid[0], mid[-1], step, True):
                new = [mid[0], mid[-1]]
            else:
                new = shortcut(hit, mid, step, rng)
            if len(new) >= len(mid):
                continue
            dense = densify(new, step)
            if _length([mid[0], *dense]) >= _length(mid) - 1e-9:
                continue
            Qn = Q[1 : a + 1] + dense + Q[b + 1 :]
            t = run[0]
            n = len(Qn)
            fresh = [
                PathSample(
                    t.station, t.zone, t.a, run[-1].b, (m + 1) / n, fk_pose(q, t.tcp), t.tcp, q,
                    kind="home", carrier=t.carrier,
                )
                for m, q in enumerate(Qn)
            ]  # fmt: skip
            stats["runs"] += 1
            stats["saved_rad"] += _length(Q) - _length([Q[0], *Qn])
            S[i0 : i1 + 1] = fresh
    return stats
