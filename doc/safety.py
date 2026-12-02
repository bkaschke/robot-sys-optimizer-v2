"""Reach envelope and reduced-speed zones (phase 14; spec §8 Safety: keep the speed zones and the
reach envelope display, drop the fence suggestion).

* Reach envelope: per stop of a plan, a sphere around the shoulder (base + d1 up) with the robot's
  reach plus the tool's length (v1 Results ▸ Safety). A layout aid, not a safety assessment.
* Reduced-speed zones: stay-out list entries with ``speed_pct`` (core.speed_zones); they never
  collide, a move ending inside runs at that share of the speed.
"""

from __future__ import annotations

import numpy as np

from core.schema import Pose, Primitive

HEAD_M = 0.15  # the tool head beyond the extension, roughly (v1)


def reach_spheres(doc, sol) -> list[tuple[np.ndarray, float]]:
    """(centre, radius) per stop of ``sol`` (world, m)."""
    from core.export import station_pose

    r = doc.robot_model()
    spec = r.spec
    reach = float(getattr(spec, "reach_m", None) or 1.0)
    tm = doc.tool_model()
    tool = float(tm.length(getattr(sol, "tool_values", None))) + HEAD_M if tm is not None else 0.0
    dh = getattr(spec, "dh", None)
    d1 = float(dh.d1) if dh is not None else 0.2
    out = []
    for st in sol.stations:
        T = station_pose(doc.get("axis"), st, doc.T_world_base())
        out.append((T[:3, 3] + T[:3, 2] * d1, reach + tool))
    return out


def new_speed_zone(existing: list, speed_pct: float = 25.0) -> Primitive:
    """A 1 x 1 x 2 m reduced-speed box, placed beside the earlier entries."""
    k = sum(1 for p in existing if p.speed_pct is not None)
    return Primitive(
        name=f"speed zone {k + 1}",
        shape="box",
        size=(1.0, 1.0, 2.0),
        attach="fixed",
        pose=Pose(xyz=(-1.5, 1.5 + 1.2 * k, 0.0)),
        speed_pct=float(speed_pct),
    )


def label(p) -> str:
    name = p.name or p.shape
    return f"{name} ({p.speed_pct:g} % speed)" if p.speed_pct is not None else f"{name} (keep out)"
