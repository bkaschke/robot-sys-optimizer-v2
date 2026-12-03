"""Tool geometry optimization: generative end effector design (phase 14; v1 Optimize ▸ Tool
geometry, opt.tool_geometry). Within the ranges of Setup ▸ Tool shape it finds the shortest tool
that reaches every target with the allowed stops, then tunes bend / offset / roll (or the head
pose) for the lowest overall cost. The project is not changed; ``use_design`` gives the items to
set when the user picks a design."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass
class ToolOptRequest:
    L_tol_mm: float = 5.0  # length found to within this
    coarse_samples: int = 6  # lengths tried before the bisection
    shape_evals: int = 30  # shape (bend / offset / roll) evaluations
    shape_method: str = "cmaes"  # opt.methods "tool_shape"
    objective: str = "weighted"  # opt.methods "tool_objective": weighted / pareto
    loop: str = "fixed"  # opt.methods "tool_loop"
    max_stations: int | None = None  # None: the project's optimizer.max_stations
    workers: int = 1
    keep_stops: bool = False  # tool only: the stops of a plan stay (``keep`` of optimize_tool)


def why_not_tool_opt(doc) -> str | None:
    """Why the tool optimizer cannot run on ``doc`` (None: it can)."""
    from core.ik import make_ik
    from doc.plan import why_not
    from doc.tool_shape import free_keys

    if doc is None:
        return "Open a project first."
    reason = why_not(doc)
    if reason:
        return reason
    ee = doc.get("tool")
    if not free_keys(ee):
        return (
            "The tool shape has nothing to optimize: give the length (or another value) a range "
            "(View ▸ Advanced mode, Setup ▸ Tool shape)."
        )
    if not getattr(make_ik(doc.robot_model()), "batch", False):
        return "Tool optimization needs a robot with an analytic IK solver (a built-in robot)."
    return None


def optimize_tool(
    doc,
    req: ToolOptRequest | None = None,
    progress: Callable[[str, float], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
    keep=None,
):
    """opt.tool_geometry.GeometryResult for the document's cell (designs best first).
    ``keep``: a plan (Solution) whose stops stay where they are, only the tool changes (tool
    only); None: the stops are planned with the tool (tool and stops together)."""
    from core.provenance import stamp
    from core.robot import Robot
    from core.speed_zones import speed_zones
    from core.stayout import scene_entries
    from doc.cycle import cycle_settings
    from doc.plan import obstacles, part_footprint, sites, world_targets
    from opt.placement import PlannerSettings
    from opt.tool_geometry import GeometrySettings
    from opt.tool_geometry import optimize_tool as run

    reason = why_not_tool_opt(doc)
    if reason:
        raise ValueError(reason)
    req = req or ToolOptRequest()
    if req.keep_stops and keep is None:
        raise ValueError("Tool only keeps the stops of a plan: run a plan first.")
    st = GeometrySettings(
        L_tol=req.L_tol_mm / 1000,
        coarse_samples=int(req.coarse_samples),
        shape_evals=int(req.shape_evals),
        shape_method=req.shape_method,
        objective=req.objective,
        loop=req.loop,
        planner=PlannerSettings(refine_evals=12),
        workers=int(req.workers),
    )
    st.planner.zoning = False
    st.keep = keep
    from doc.plan import _with_pref

    st.check = _with_pref(doc, st.check)  # the project's arm configuration preference
    if keep is not None:
        st.loop = "fixed"
    st.planner.cycle = cycle_settings(doc)
    st.planner.speed_zones = tuple(speed_zones(doc.get("stayouts"), doc.resolve))
    ee = doc.get("tool")
    site_obj = sites(doc)
    k = 1 if site_obj is None else int(req.max_stations or doc.get("optimizer").max_stations)
    weights = doc.get("optimizer").weights
    from core import collision_config as cc
    from doc.plan import collision_config

    before = cc.current()
    cc.use(collision_config(doc))  # the project's geometry per body (opt.tool_eval reads current())
    try:
        r = run(
            Robot(doc.robot_model().spec),
            ee,
            doc.resolve(ee.urdf) if ee.urdf else None,
            doc.part_mesh(),
            doc.T_world_part().copy(),
            doc.T_world_base().copy(),
            world_targets(doc),
            part_footprint(doc),
            weights,
            k,
            st=st,
            progress=progress,
            cancelled=cancelled,
            sites=site_obj,
            obstacles=scene_entries(obstacles(doc)),
        )
    finally:
        cc.use(before)
    prov = stamp({"shape": st.shape_method, "loop": st.loop, "objective": st.objective}, st, weights)
    for d in r.designs:
        d.solution.provenance = {**prov, **(d.solution.provenance or {})}
    return r


def design_tool(doc, design):
    """The project's tool with ``design``'s shape as its nominal (ranges kept)."""
    ee = doc.get("tool")
    x = ee.extension
    nominal = x.nominal.model_copy(
        update={k: getattr(design.values, k) for k in type(x.nominal).model_fields}
    )
    return ee.model_copy(update={"extension": x.model_copy(update={"nominal": nominal})})


def use_design(doc, design) -> dict:
    """Items to set (one undo step): the tool with the design's shape and the design's plan."""
    return {"tool": design_tool(doc, design), "results": [design.solution]}


def design_text(design, pose: bool = False) -> str:
    v = design.values
    if pose:
        return (
            f"head {v.x * 1000:.0f}, {v.y * 1000:.0f}, {v.z * 1000:.0f} mm; "
            f"{v.rx_deg:.0f}, {v.ry_deg:.0f}, {v.rz_deg:.0f}°"
        )
    out = f"L {v.L * 1000:.0f} mm"
    if abs(v.theta_deg) > 1e-6:
        out += f", bend {v.theta_deg:.0f}°"
    if abs(v.d) > 1e-9:
        out += f", offset {v.d * 1000:.0f} mm"
    if abs(v.roll_deg) > 1e-6:
        out += f", roll {v.roll_deg:.0f}°"
    return out
