"""The one planner (v2 design 6.8a), headless: what v1 ran from its GUI (``ui/plan_job.py``,
``ui/stations.py``, ``ui/rules_ui.py``), reading a ``Document``.

Presets (one planner, fewer choices):

- **quick**: no refinement, zones or station areas (v1 *Quick plan*);
- **thorough**: refined, zoned, connected station areas (v1 *Plan stations*, its defaults);
- **rules**: the fewest stations meeting every rule (v1 *Rules only*);
- **check**: no search: how the targets are reached from where the base stands now.

Planning never changes the document; the caller adds the plans it keeps (``Document.record_study``).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace

import numpy as np

from core.schema import Solution, Station, TargetGroup

PRESETS = ("quick", "thorough", "rules", "check")
LABELS = {
    "quick": "Quick (cost based, no refinement)",
    "thorough": "Cost based (refined, zoned)",
    "rules": "Rule based (fewest stations meeting the chosen rules)",
    "check": "Check only (from where the base is now)",
}
RULES_OBJECTIVES = ("Fewest stations", "Fewest groups")  # opt.rules_plan.OBJECTIVES


@dataclass
class PlanRequest:
    preset: str = "thorough"
    max_stations: int | None = None  # None: the project's optimizer.max_stations
    step_mm: float = 100.0  # candidate grid
    zoning: bool = True
    areas: bool = True
    refine: str = "cmaes"
    rules_objective: str = "Fewest stations"
    sing_pct: float = 5.0  # rules: poses below this % of the best manipulability are skipped
    rules: tuple = (1, 2, 3, 4, 5, 6)  # rules: opt.rules_plan.RULES that must hold (2-4 always)
    workers: int = 1
    # phase 14 (Advanced mode): v1's station planner options
    require_all: bool = False  # must be met: every point reached
    require_one_config: bool = False  # must be met: one arm configuration per group
    objective: str = "weighted"  # opt.methods "station_objective": weighted / pareto / robust
    pareto_keys: tuple = ("stations", "cycle", "clearance")
    robust_measure: str = "Worst case"  # opt.robust.MEASURES
    robust_samples: int = 10
    include_edges: bool = False  # plan, add the edge gaps as targets, plan again


@dataclass
class PlanOutcome:
    plans: list = field(default_factory=list)  # [(Solution, {point id: PointResult})], best first
    status: str = ""
    seconds: float = 0.0
    costs: dict = field(default_factory=dict)  # mount height -> quick cost (doc.plan_fixed)


def why_not(doc) -> str | None:
    """The first input the planner is missing, as a sentence; None when it can plan."""
    p = doc.project
    if p.robot is None:
        return "Choose a robot first (Setup panel)."
    if p.end_effector is None:
        return "Choose or import a tool first (Setup panel)."
    if p.part is None:
        return "Import a part first (File ▸ Import part)."
    if not p.targets.points:
        return "Make targets on the part first (Targets panel)."
    from core.ik import make_ik

    if not getattr(make_ik(doc.robot_model()), "batch", False):
        return (
            "Planning needs an analytic IK solver (spec.yaml ik: ur_analytic, opw or offset_wrist); "
            "this robot has only the numeric one."
        )
    return None


# --- inputs ----------------------------------------------------------------------------------


def world_targets(doc, skip=()):
    """The targets as the planner wants them (world and part frame, group per point)."""
    from core import targets as tg
    from opt.placement import Targets

    t = doc.get("targets")
    ids, P, N, G = tg.as_arrays(t)
    if len(skip):
        keep = ~np.isin(ids, np.asarray(list(skip), int))
        ids, P, N, G = ids[keep], P[keep], N[keep], [g for g, k in zip(G, keep, strict=True) if k]
    Tp = doc.T_world_part()
    groups = {g.name: g for g in t.groups}
    per = [groups.get(g) or TargetGroup(name=g) for g in G]
    return Targets(
        ids, P @ Tp[:3, :3].T + Tp[:3, 3], N @ Tp[:3, :3].T, P, N, per, np.array([g.tilt_deg for g in per])
    )


def part_footprint(doc) -> np.ndarray:
    """World-xy box of the part (lo, hi)."""
    b = doc.part_mesh().bounds
    corners = np.array([[x, y, z] for x in b[:, 0] for y in b[:, 1] for z in b[:, 2]])
    Tp = doc.T_world_part()
    w = corners @ Tp[:3, :3].T + Tp[:3, 3]
    return np.array([w[:, :2].min(axis=0), w[:, :2].max(axis=0)])


def obstacles(doc) -> list:
    from core.stayout import obstacles as obs

    return obs(doc.get("stayouts"), doc.resolve)


def sites(doc):
    """Where the base may stand: the carrier's stops (movable), None for a fixed base."""
    from opt.sites import CarrierSites

    b = doc.get("axis")
    if b.mode != "movable" or doc.project.part is None:
        return None
    if b.carrier == "mobile" and b.robot_sides() and b.fixed_standoff_m is not None:
        from opt.contour import ContourSites

        return ContourSites(doc.carrier(), doc.part_mesh(), doc.T_world_part(), obstacles=obstacles(doc))
    return CarrierSites(doc.carrier(), doc.part_mesh(), doc.T_world_part(), obstacles=obstacles(doc))


def collision_config(doc):
    """The process's collision settings with the project's geometry per body."""
    from core.collision_config import current
    from core.collision_mesh import Geom

    bodies = doc.get("collision").bodies
    geom = {k: Geom(mode=b.mode, faces=b.faces, wrap_mm=b.wrap_mm) for k, b in bodies.items()}
    return current().replace(geom=geom)


def _with_pref(doc, check):
    """``check`` (or the default settings) with the project's arm configuration preference."""
    import dataclasses

    from core.feasibility import CheckSettings

    return dataclasses.replace(check or CheckSettings(), config_pref=doc.joint_pref_settings())


def build_checker(doc, robot, site_obj, workers: int = 1, say=None, check=None):
    """The exact checker (part, carrier bodies, stay-out zones); a check pool when workers > 1."""
    from core.stayout import scene_entries
    from opt.parallel import CheckerSpec, pool_for

    bb, wb = site_obj.scene_bodies() if site_obj is not None else ([], [])
    cs = CheckerSpec(
        robot.spec,
        doc.tool_model(),
        doc.part_mesh(),
        doc.T_world_base().copy(),
        doc.T_world_part().copy(),
        bb,
        wb,
        scene_entries(obstacles(doc)),
        collision=collision_config(doc),
        check=_with_pref(doc, check),
    )
    checker = cs.build()
    if workers > 1:
        if say:
            say(f"starting {workers} check workers", 0.0)
        try:
            checker.pool = pool_for(cs, workers)
        except Exception:  # noqa: BLE001 - e.g. a setup that does not pickle: serial checks
            pass
    return checker


def settings_for(doc, req: PlanRequest):
    """v1's PlannerSettings for a preset (``ui/stations.start``)."""
    from core.speed_zones import speed_zones
    from doc.cycle import cycle_settings
    from opt.placement import PlannerSettings

    static = doc.get("axis").mode != "movable"
    k = 1 if static else int(req.max_stations or doc.get("optimizer").max_stations)
    common = dict(
        max_stations=k,
        candidate_step=req.step_mm / 1000,
        require_all=req.require_all,
        require_one_config=req.require_one_config,
        cycle=cycle_settings(doc),
        speed_zones=tuple(speed_zones(doc.get("stayouts"), doc.resolve)),
    )
    if req.preset == "quick":
        return PlannerSettings(**common, refine=False, zoning=req.require_one_config, areas=False, patience=1)
    return PlannerSettings(
        **common,
        refine=req.refine != "none",
        refine_method=req.refine,
        zoning=req.zoning or req.require_one_config,
        areas=req.areas,
    )


# --- planning ---------------------------------------------------------------------------------


def _check_current(doc, robot, checker, progress, cancelled) -> PlanOutcome:
    T = doc.T_world_base()
    res = checker.check_all(
        doc.get("targets"),
        progress=(lambda i, n: progress(f"checking {i}/{n}", i / max(n, 1))) if progress else None,
        cancelled=cancelled,
    )
    results = {r.id: r for r in res}
    ok = [r.id for r in res if r.status != "unreachable"]
    bad = [r.id for r in res if r.status == "unreachable"]
    carrier = {}
    if doc.get("axis").mode == "movable":
        c = doc.carrier()
        carrier = c.values_for_base(T)
    sol = Solution(
        label="Check: current base",
        stations=[Station(xyz=tuple(T[:3, 3]), yaw=float(np.arctan2(T[1, 0], T[0, 0])), carrier=carrier)],
        assignment=dict.fromkeys(ok, 0),
        unreached=bad,
        planner="check",
    )
    return PlanOutcome([(sol, results)], f"{len(ok)} of {len(res)} points reached from the current base.")


def plan(
    doc,
    req: PlanRequest,
    progress: Callable[[str, float], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
    on_solution: Callable[[Solution, dict], None] | None = None,
) -> PlanOutcome:
    """Plan the document's cell with ``req``. Raises ``ValueError`` when an input is missing."""
    from core.feasibility import CancelledError
    from core.provenance import stamp
    from core.robot import Robot
    from core.schema import length_ref
    from opt.placement import plan_stations
    from opt.reachability import map_for_tcps

    reason = why_not(doc)
    if reason:
        raise ValueError(reason)
    if req.preset not in PRESETS:
        raise ValueError(f"unknown preset {req.preset!r}")
    t0 = time.time()
    say = progress or (lambda msg, f: None)
    is_cancelled = cancelled or (lambda: False)
    robot = Robot(doc.robot_model().spec)
    site_obj = sites(doc)
    if is_cancelled():
        return PlanOutcome([], "Cancelled.", time.time() - t0)
    try:
        if req.preset == "check":
            checker = build_checker(doc, robot, site_obj, req.workers, say)
            out = _check_current(doc, robot, checker, progress, is_cancelled)
            out.seconds = time.time() - t0
            return out
        st = settings_for(doc, req)
        weights = doc.get("optimizer").weights
        ee, tm = doc.get("tool"), doc.tool_model()
        prov = stamp(
            {"preset": req.preset, "refinement": st.refine_method if st.refine else "none"}, st, weights
        )
        say("loading reachability map (first time per tool length: ~1 min)", 0.0)
        rmap = map_for_tcps(
            robot,
            tm,
            [c.name for c in ee.tcps],
            cancelled=is_cancelled,
            any_offset=ee.extension.type in ("pose", "bent2"),
        )
        checker = build_checker(doc, robot, site_obj, req.workers, say)
        t = world_targets(doc)
        args = dict(
            t=t,
            T_base0=doc.T_world_base().copy(),
            fp=part_footprint(doc),
            weights=weights,
            L=tm.length(),
            L_ref=length_ref(ee.extension),
        )

        def streamed(sol, res) -> None:
            sol.provenance = {**prov, **(sol.provenance or {})}
            sol.planner = sol.planner or req.preset
            if on_solution:
                on_solution(sol, res)

        if req.preset == "rules":
            plans, status = _rules(req, rmap, checker, st, args, site_obj, say, is_cancelled)
            for sol, res in plans:
                streamed(sol, res)
            return PlanOutcome(plans, status, time.time() - t0)
        special = req.objective in ("pareto", "robust")
        fin: list = []
        plans = plan_stations(
            rmap,
            checker,
            args["t"],
            args["T_base0"],
            args["fp"],
            weights,
            st,
            args["L"],
            args["L_ref"],
            on_solution=None if special else streamed,
            progress=say,
            cancelled=is_cancelled,
            sites=site_obj,
            finisher=fin,
        )
        if special and plans and fin:
            plans = _objective(req, plans, fin[0], checker, args["t"], weights, st, say, is_cancelled)
            for sol, res in plans:
                streamed(sol, res)
    except CancelledError:
        return PlanOutcome([], "Cancelled.", time.time() - t0)
    if is_cancelled():
        return PlanOutcome(list(plans), "Cancelled; the plans found so far are kept.", time.time() - t0)
    for sol, _res in plans:
        sol.provenance = {**prov, **(sol.provenance or {})}
        sol.planner = sol.planner or req.preset
    status = f"{len(plans)} plan(s); best {plans[0][0].label}" if plans else "No plan found."
    if plans:
        from doc.axis_length import short_note

        note = short_note(doc, plans[0][0].unreached)
        status = f"{status}. {note}" if note else status
    return PlanOutcome(list(plans), status, time.time() - t0)


def _objective(req, plans, fin, checker, t, weights, st, say, cancelled):
    """v1 plan_job: the Pareto front of trade-off plans, or the plans scored by their worst case
    under part / station tolerance, in place of the cheapest-first list."""
    from core.feasibility import CancelledError

    finish, used_sites = fin
    try:
        if req.objective == "pareto":
            from opt.pareto import station_front

            keys = tuple(req.pareto_keys) or ("stations", "cycle", "clearance")
            out = station_front(
                finish, used_sites, t, plans, keys, st.refine_radius, st.refine_evals, 1, say, cancelled
            )
            n = len(out)
            for i, (sol, _res) in enumerate(out):
                sol.label = f"Pareto {i + 1}/{n}: {sol.label}"
                sol.planner = "pareto"
            return list(out)
        from opt.robust import station_robust
        from opt.tolerance import ToleranceSettings

        out = station_robust(
            finish,
            used_sites,
            checker,
            t,
            plans,
            ToleranceSettings(samples=int(req.robust_samples)),
            req.robust_measure,
            float(weights.unreached),
            st.refine_radius,
            st.refine_evals,
            say,
            cancelled,
        )
        for sol, _res in out:
            sol.label = f"Robust: {sol.label}"
            sol.planner = "robust"
        return list(out)
    except CancelledError:
        return plans


def copy_with(doc, **items):
    """A copy of ``doc`` with these items replaced (and no plans): for runs on a variant."""
    from doc.document import FIELDS, Document
    from doc.extras import EXTRAS

    upd = {FIELDS[k]: v for k, v in items.items()}
    upd.setdefault("results", [])
    project = doc.project.model_copy(update=upd)
    extras = {k: doc.get(k) for k in EXTRAS}
    return Document(project, doc.folder, None, doc.get("features"), doc.get("system"), extras)


def add_edge_targets(doc, edge):
    """The targets with each edge gap added to its nearest target's group (v1 *Densify edges*)."""
    from core import targets as tg

    t = doc.get("targets")
    if edge is None or not edge.gaps:
        return t
    group = {p.id: p.group for p in t.points}
    default = t.groups[0].name if t.groups else "default"
    by: dict[str, list] = {}
    for e in edge.gaps:
        by.setdefault(group.get(e.near, default), []).append(e)
    for g, es in by.items():
        t = tg.append_points(t, np.array([e.p for e in es]), np.array([e.n for e in es]), g)
    return t


ALWAYS_RULES = (2, 3, 4)  # orientation, joint limits, collision: what "reached" means


def rules_of(chosen) -> set[int]:
    """The rules a rule-based plan must meet: ``chosen`` plus the reach rules. Raises
    ValueError for a number that is not a rule."""
    from opt.rules_plan import RULES

    out = {int(r) for r in chosen}
    bad = out - set(RULES)
    if bad:
        raise ValueError(f"no rule {sorted(bad)[0]} (rules are {min(RULES)}-{max(RULES)})")
    return out | set(ALWAYS_RULES)


def _rules(req, rmap, checker, base_st, args, site_obj, say, cancelled):
    """v1 ``ui/rules_ui.run``: fewest stations (or groups) meeting every rule."""
    from opt.placement import plan_stations
    from opt.rules_plan import only, plan_rules, rule_counts, rule_texts

    rules = rules_of(req.rules)
    if 6 in rules:
        checker.settings.min_manip = float(req.sing_pct) / 100.0 * float(rmap.max_manip)

    def run_k(k: int, exclude):
        st = replace(
            base_st,
            first_k=k,
            max_stations=k,
            refine=False,
            zoning=5 in rules,
            require_all=1 in rules,
            require_one_config=5 in rules,
            patience=0,
            exclude=exclude or (),
            skip_below_min=exclude is not None,
        )
        out = plan_stations(
            rmap,
            checker,
            args["t"],
            args["T_base0"],
            args["fp"],
            args["weights"],
            st,
            args["L"],
            args["L_ref"],
            cancelled=cancelled,
            sites=site_obj,
        )
        return out[0] if out else None

    res = plan_rules(
        run_k,
        req.rules_objective,
        base_st.max_stations,
        patience=base_st.patience,
        cancelled=cancelled,
        say=lambda m: say(m, 0.5),
        rules=rules,
    )
    if res.best is None:
        return [], "No plan found (rules only)."
    sol, results = res.best
    sol.violations = rule_texts(only(rule_counts(sol, results), rules), len(sol.stations))
    sol.planner = f"rules: {req.rules_objective.lower()}"
    status = (
        f"Rules: all chosen rules met. Best: {sol.label}."
        if res.passed
        else f"No plan meets every rule. Closest: {sol.label} ({'; '.join(sol.violations)})."
    )
    return [(sol, results)], status


def edge_check(doc, sol, results: dict, progress=None, cancelled=None, workers: int = 1):
    """Dense reach check of a plan where its stops and zones meet (v1 *Check edge points*):
    ``core.edge_check.EdgeResult`` (gaps = edge points no stop reaches)."""
    from core import edge_check as ec
    from core import targets as tg
    from core.export import station_pose
    from core.robot import Robot

    say = progress or (lambda msg, f: None)
    robot = Robot(doc.robot_model().spec)
    ids, P, N, _ = tg.as_arrays(doc.get("targets"))
    stop_of, zone_of, low = ec.plan_maps(sol, results)
    h = ec.spacing_of(P)
    say("placing edge points", 0.0)
    pts = ec.edge_points(doc.part_mesh(), ids, P, N, stop_of, zone_of, low, spacing=h)
    checker = build_checker(doc, robot, sites(doc), workers, say)
    t = world_targets(doc)
    group = {int(pid): g for pid, g in zip(t.ids, t.groups, strict=True)}
    T_stops = [station_pose(doc.get("axis"), st, doc.T_world_base()) for st in sol.stations]
    gaps = ec.check_edges(
        checker,
        pts,
        T_stops,
        lambda pid: group[int(pid)],
        cancelled,
        lambda f: say(f"checking {len(pts)} edge points", f),
        pool=checker.pool,
    )
    return ec.EdgeResult(sol.label, pts, gaps, h, key=sol.key)
