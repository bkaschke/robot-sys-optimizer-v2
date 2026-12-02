"""Stop poses for markers and robot ghosts (design 6.4; user, 2026-12-02): per stop of a plan the
robot base pose, the carrier values and one joint pose to draw the robot in."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class StopPose:
    index: int
    T_world_base: np.ndarray
    carrier: dict = field(default_factory=dict)
    q: np.ndarray | None = None  # the first reached point's joints, else home (None: no robot)


def stop_poses(doc, sol, res: dict | None = None) -> list[StopPose]:
    """One pose per stop of ``sol``; ``res``: point id -> PointResult (joints), None: home pose."""
    from core.export import station_pose

    home = doc.home_q()
    first: dict[int, np.ndarray] = {}
    for pid in sorted(int(i) for i in sol.assignment):
        s = int(sol.assignment[pid])
        r = (res or {}).get(pid)
        if (
            s not in first
            and r is not None
            and getattr(r, "q", None) is not None
            and r.status != "unreachable"
        ):
            first[s] = np.asarray(r.q, float)
    out = []
    for i, st in enumerate(sol.stations):
        T = station_pose(doc.get("axis"), st, doc.T_world_base())
        q = first.get(i, None if home is None else np.asarray(home, float))
        out.append(StopPose(i, np.asarray(T, float), dict(st.carrier or {}), q))
    return out
