"""Mobile base: the side facing the part and the standoff range (GitHub #5), for Setup.

With at least one robot side chosen and a smallest standoff, the planner puts the stops on a
contour around the part (``opt.contour``): the chosen side turned to the part, parallel to its
edge, the gap (base outline to part outline, top view) between the smallest and the largest
standoff, and only along the part sides allowed. No side chosen: the free x, y, heading search.

``band_quads`` gives the floor band the base's facing side may stand in, one quad per allowed part
side (part frame box grown by the two standoffs, drawn at floor height in the world).
"""

from __future__ import annotations

import numpy as np

ROBOT_SIDES = ("front", "back", "left", "right")
PART_SIDES = ("+x", "-x", "+y", "-y")


def set_contour(base, sides, part_sides, lo_m: float | None, hi_m: float | None):
    """``base`` with the contour settings; no ``sides``: contour off (free search)."""
    sides = [s for s in ROBOT_SIDES if s in set(sides)]
    part_sides = [s for s in PART_SIDES if s in set(part_sides)]
    if not sides:
        upd = {
            "facing": None,
            "facings": [],
            "part_sides": part_sides,
            "fixed_standoff_m": None,
            "max_standoff_m": None,
        }
    else:
        if lo_m is None or lo_m < 0:
            raise ValueError("the smallest standoff must be 0 or more")
        hi = None if hi_m is None or abs(float(hi_m) - float(lo_m)) < 1e-9 else float(hi_m)
        if hi is not None and hi < lo_m:
            raise ValueError("the largest standoff must be at least the smallest")
        upd = {
            "facing": sides[0],
            "facings": sides,
            "part_sides": part_sides,
            "fixed_standoff_m": float(lo_m),
            "max_standoff_m": hi,
        }
    data = base.model_dump()
    data.update(upd)
    return type(base).model_validate(data)


def contour_of(base) -> tuple[list[str], list[str], float | None, float | None]:
    """(robot sides, part sides, smallest, largest standoff) as set; largest = smallest when fixed."""
    lo = base.fixed_standoff_m
    hi = base.max_standoff_m if base.max_standoff_m is not None else lo
    return base.robot_sides(), list(base.part_sides), lo, hi


def band_quads(doc) -> list[tuple[np.ndarray, str]]:
    """(4 x 3 world corners, part side) of the floor band per allowed part side; [] when the
    contour is off or there is no part."""
    b = doc.get("axis")
    if doc.project.part is None or b.carrier != "mobile" or not b.robot_sides() or b.fixed_standoff_m is None:
        return []
    _sides, part_sides, lo, hi = contour_of(b)
    hi = max(hi, lo + 0.02)  # a fixed standoff: a thin band
    (x0, y0, _), (x1, y1, _) = doc.part_mesh().bounds
    T = doc.T_world_part()

    def world(pts):
        P = np.array([[x, y, 0.0] for x, y in pts]) @ T[:3, :3].T + T[:3, 3]
        P[:, 2] = 0.002  # on the floor, just above it
        return P

    quads = {
        "+x": [(x1 + lo, y0 - lo), (x1 + hi, y0 - hi), (x1 + hi, y1 + hi), (x1 + lo, y1 + lo)],
        "-x": [(x0 - lo, y1 + lo), (x0 - hi, y1 + hi), (x0 - hi, y0 - hi), (x0 - lo, y0 - lo)],
        "+y": [(x1 + lo, y1 + lo), (x1 + hi, y1 + hi), (x0 - hi, y1 + hi), (x0 - lo, y1 + lo)],
        "-y": [(x0 - lo, y0 - lo), (x0 - hi, y0 - hi), (x1 + hi, y0 - hi), (x1 + lo, y0 - lo)],
    }
    return [(world(quads[s]), s) for s in (part_sides or PART_SIDES)]
