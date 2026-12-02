"""Fixed-for-the-job DOFs (v2 design 6.8a): an outer search around the planner. The mount height
(pedestal, riser, gantry drop, rail riser) has a user range; each level is planned quickly on a copy
of the document, then the requested preset runs at the best level. Like v1's tool-length and gantry
frame searches.
"""

from __future__ import annotations

import time

import numpy as np

from doc.document import Document
from doc.plan import PlanOutcome, PlanRequest, plan
from doc.system import MOBILE, apply_z


def current_z(doc) -> float:
    s = doc.get("system")
    if s.kind in ("static",):
        return float(doc.T_world_base()[2, 3])
    return float(doc.get("axis").T_mount.xyz[2])


def z_values(doc, n: int = 5) -> list[float]:
    """Mount heights to try: ``n`` levels across the range; the current height without one."""
    s = doc.get("system")
    if s.z_range is None or s.kind in MOBILE:
        return [current_z(doc)]
    lo, hi = s.z_range
    if hi - lo < 1e-9:
        return [float(lo)]
    return [float(v) for v in np.linspace(lo, hi, max(n, 2))]


def at_z(doc, z: float) -> Document:
    """A copy of the document with the mount at height ``z`` (for planning only)."""
    base, robot = apply_z(doc.get("axis"), doc.get("robot"), doc.get("system"), z)
    project = doc.project.model_copy(update={"base": base, "robot": robot})
    return Document(project, doc.folder, features=doc.get("features"), system=doc.get("system"))


def plan_with_z(doc, req: PlanRequest, n: int = 5, progress=None, cancelled=None) -> PlanOutcome:
    """Plan at the best mount height in the range (``outcome.costs``: quick cost per height)."""
    say = progress or (lambda msg, f: None)
    stop = cancelled or (lambda: False)
    t0 = time.time()
    zs = z_values(doc, n)
    costs: dict[float, float] = {}
    quick: dict[float, PlanOutcome] = {}
    if len(zs) > 1:
        for i, z in enumerate(zs):
            if stop():
                return PlanOutcome([], "Cancelled.", time.time() - t0)
            say(f"mount height {z * 1000:.0f} mm ({i + 1}/{len(zs)})", i / (len(zs) + 1))
            o = plan(
                at_z(doc, z),
                PlanRequest(preset="quick", step_mm=req.step_mm, max_stations=req.max_stations),
                cancelled=stop,
            )
            quick[z] = o
            costs[z] = o.plans[0][0].cost if o.plans else float("inf")
        best = min(costs, key=costs.get)
    else:
        best = zs[0]
    if req.preset == "quick" and best in quick:
        out = quick[best]
    else:
        out = plan(at_z(doc, best) if len(zs) > 1 else doc, req, progress=progress, cancelled=stop)
    for sol, _res in out.plans:
        sol.provenance = {**(sol.provenance or {}), "mount z": f"{best:.4f}"}
    if len(zs) > 1:
        out.status = f"Best mount height {best * 1000:.0f} mm (of {len(zs)} tried). " + out.status
    out.costs = costs
    out.seconds = time.time() - t0
    return out
