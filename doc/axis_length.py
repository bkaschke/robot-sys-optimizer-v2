"""Rail / gantry length and the part (GitHub #14, the user's answer to Q1, 2026-12-03).

*Adaptive length* (``SystemSettings.adaptive_length``): before a plan, the rail's (gantry's) travel is
lengthened so the carriage can stand over every target along the axis; the axis bodies follow
(``doc.system.set_range``). Off: the axis keeps its length, the planner finds the stops that reach
the most points, and ``short_note`` says how many points the length left out of reach.
"""

from __future__ import annotations

import numpy as np

AXES = {"rail": ("x",), "floor_xy": ("x", "y"), "gantry": ("x", "y")}
ROUND_M = 0.05  # lengthened ranges end on this grid
LABEL = {"rail": "rail", "floor_xy": "floor rails", "gantry": "gantry"}


def _axes(doc) -> tuple[str, ...]:
    b = doc.get("axis")
    if b.mode != "movable" or doc.project.part is None:
        return ()
    return AXES.get(doc.get("system").kind, ())


def _local(doc) -> np.ndarray:
    """Target positions in the axis frame (base.pose), n x 3."""
    from core.transforms import pose_to_matrix
    from doc.plan import world_targets

    t = world_targets(doc)
    T = np.linalg.inv(pose_to_matrix(doc.get("axis").pose))
    P = np.asarray(t.P_world, float)
    return P @ T[:3, :3].T + T[:3, 3]


def needed(doc) -> dict[str, tuple[float, float]]:
    """Travel per axis that puts the carriage over every target (current range widened, never
    narrowed); empty when nothing needs to change or the system has no linear axis."""
    names = _axes(doc)
    if not names or not doc.get("targets").points:
        return {}
    L = _local(doc)
    j = doc.get("axis").joints
    out = {}
    for k, name in enumerate(names):
        cur = getattr(j, name)
        lo = float(np.floor(L[:, k].min() / ROUND_M) * ROUND_M)
        hi = float(np.ceil(L[:, k].max() / ROUND_M) * ROUND_M)
        new = (min(lo, cur[0]), max(hi, cur[1]))
        if new[0] < cur[0] - 1e-6 or new[1] > cur[1] + 1e-6:
            out[name] = new
    return out


def adapted(doc):
    """(axis, system) with the lengthened travel, or None when adaptive length is off or the axis
    already covers the part."""
    from doc.system import set_range

    s = doc.get("system")
    if not getattr(s, "adaptive_length", False):
        return None
    need = needed(doc)
    if not need:
        return None
    base = doc.get("axis")
    for name, (lo, hi) in need.items():
        base, s = set_range(base, s, name, lo, hi)
    return base, s


def describe(base) -> str:
    """'9.40 m' / '9.40 x 3.20 m': the axis lengths."""
    L = base.axis_length_m
    vals = [L[k] for k in ("x", "y") if k in L]
    return " x ".join(f"{v:.2f}" for v in vals) + " m" if vals else ""


def short_ids(doc, unreached) -> list[int]:
    """Unreached points beyond what the carriage can reach from the ends of its travel."""
    names = _axes(doc)
    if not names or not unreached:
        return []
    r = doc.robot_model().spec
    reach = float(getattr(r, "reach_m", None) or 2.0)
    tm = doc.tool_model()
    reach += float(tm.length()) if tm is not None else 0.0
    L = _local(doc)
    ids = [p.id for p in doc.get("targets").points]
    j = doc.get("axis").joints
    bad = set(map(int, unreached))
    out = []
    for i, pid in enumerate(ids):
        if pid not in bad:
            continue
        for k, name in enumerate(names):
            lo, hi = getattr(j, name)
            if L[i, k] < lo - reach or L[i, k] > hi + reach:
                out.append(pid)
                break
    return out


def short_note(doc, unreached) -> str:
    """The sentence for the plan status when the axis length left points out of reach."""
    s = doc.get("system")
    if getattr(s, "adaptive_length", False):
        return ""
    n = len(short_ids(doc, unreached))
    if not n:
        return ""
    what = LABEL.get(s.kind, "axis")
    return (
        f"{n} point(s) are out of reach because the {what} is too short; "
        "turn on Adaptive length (Plan panel) to lengthen it to the part."
    )
