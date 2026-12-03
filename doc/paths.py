"""Path build (design phase 7): v1's ``ui/simulate.build`` and ``ui/sim_build`` without the GUI.

The paths of one plan: home pick, ``core.paths.trace`` (pattern order per group, lifts, home and
carrier moves between stops), the swept-motion check, the tool spin chosen along the path when it
is better, and the cycle time (``core.cycle_time.path_time``). Defaults are v1's.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from doc.plan import build_checker, sites


@dataclass(frozen=True)
class PathSettings:
    step_mm: float = 20.0
    jump_deg: float = 20.0
    lift_mm: float = 30.0
    home: bool = True  # home between stops
    drive: bool = True  # plan the carrier moves between stops
    motion_check: bool = True  # swept check between samples
    order: str = "pattern"  # opt.methods "point_order": pattern / gtsp
    between: str = "direct"  # core.paths.BETWEEN
    spin_opt: bool = True
    smooth: bool = True
    pattern: str = "Zigzag"  # core.patterns.PATTERNS
    timing: str = "topp"  # core.cycle_time: "topp" (time-optimal) or "trapezoid"
    coordinated: bool = False  # core.coordinated: the rail / gantry moves while the arm works
    # review round 2026-12-02: shortcut the chained joint moves of a stop (core.path_shortcut)
    shortcut: bool = True


@dataclass
class PathOutcome:
    plan: object  # core.paths.PathPlan
    cycle: dict
    times: list = field(default_factory=list)
    home_q: np.ndarray | None = None
    home_note: str = ""
    key: str = ""
    targets_key: str = ""
    spin_used: bool | None = None
    blocked: list = field(default_factory=list)


def why_not_paths(doc, sol, results) -> str:
    if doc.get("robot") is None:
        return "Choose a robot first."
    if sol is None:
        return "Run the planner first, then build the paths of a plan."
    if not results:
        return "This plan has no joint solutions (it was loaded from a project): re-run the planner."
    return ""


def targets_key(doc) -> str:
    return doc.get("targets").model_dump_json()


def _carrier_path(doc, sol, step: float, checker):
    """v1 ui.sim_build.carrier_path: fn(k_from, k_to, arm_q) -> [(values, T_world_base, clear)]."""
    from core.carrier import lift_levels

    s = sites(doc) if doc.get("axis").mode == "movable" else None
    if s is None or not hasattr(s, "transit") or not all(st.carrier for st in sol.stations):
        return None
    lifted = "lift" in getattr(s, "dofs", ())

    def clear(moves, arm_q) -> bool:
        if not all(ok for _, _, ok in moves):
            return False
        if checker is None or arm_q is None:
            return True
        for _, T, _ in moves:
            checker.set_base(T)
            if checker.scene.collides(arm_q):
                return False
        return True

    def path(a: int, b: int, arm_q=None):
        A, B = sol.stations[a].carrier, sol.stations[b].carrier
        if not lifted:
            return [(d, s.T(d), ok) for d, ok in s.transit(A, B, step)]
        lo, hi = s.bounds[s.dofs.index("lift")]
        heights = [lo, *(E["lift"] for E in (A, B) if "lift" in E), *lift_levels(lo, hi)]
        first = None
        for h in dict.fromkeys(round(float(h), 6) for h in heights):
            moves = [(d, s.T(d), ok) for d, ok in s.transit_staged(A, B, step, h)]
            if first is None:
                first = moves
            if clear(moves, arm_q):
                return moves
        return first

    return path


def _patterns(doc, settings: PathSettings):
    """(pattern, pattern_of) as v1 ui.sim_fields.group_patterns (turn lifts off)."""
    from core.patterns import PatternSettings

    pattern = PatternSettings(settings.pattern)
    own = {g.name: g.pattern for g in doc.get("targets").groups if g.pattern}
    if not own:
        return pattern, None
    return pattern, lambda name: replace(pattern, pattern=own[name]) if name in own else None


def _direction(doc):
    from core.path_direction import Direction

    tool = doc.get("tool")
    if tool is None:
        return None
    by = {t.name: t for t in tool.tcps}
    if all(t.travel == "free" for t in by.values()):
        return None
    return lambda name: (
        Direction(by[name].travel, by[name].overrun_mm / 1000)
        if name in by and by[name].travel != "free"
        else None
    )


def _slow(doc, plan):
    """v1 ui.safety_ui.reduced_speed_fn: speed share at a sample, or None without slow zones."""
    from core.speed_zones import share_at, speed_zones

    zones = speed_zones(doc.get("stayouts"), doc.resolve)
    if not zones or doc.get("part") is None:
        return None
    Tp = doc.T_world_part()
    return lambda sample: float(share_at(zones, (Tp @ sample.T_part_tcp)[:3, 3])[0])


def cycle_of(doc, plan, times: list | None = None, timing: str | None = None) -> dict:
    import dataclasses

    from core.cycle_time import path_time
    from doc.cycle import cycle_settings

    cs = cycle_settings(doc)
    if timing:
        cs = dataclasses.replace(cs, timing=timing)
    vlim = doc.robot_model().model.velocityLimit
    return path_time(plan, cs, vlim, _slow(doc, plan), times)


def _shortcut(checker, plan, poses) -> dict:
    """core.path_shortcut on traced paths: each stop's collision test with its base set."""
    from core.path_shortcut import shortcut_joint_moves
    from core.paths import HOME_STEP

    T0 = checker.T_world_base.copy()

    def hit_at(k, tcp):
        checker.set_base(plan.stations[k].T_world_base)  # also for fk_pose below
        return lambda q: checker.scene.collides(q, tcp)

    def fk_pose(q, tcp):
        return (
            np.linalg.inv(checker.T_base_part)
            @ checker.robot.fk(np.asarray(q, float))
            @ checker.T_flange_tcp[tcp]
        )

    try:
        return shortcut_joint_moves(plan, hit_at, fk_pose, HOME_STEP)
    finally:
        checker.set_base(T0)


def surface_speed(doc, out) -> dict:
    """How well built paths hold the process speed (review round 2026-12-02): over all process
    runs, ``held`` = share of the surface length moved at the speed (end ramps count as held),
    ``dips`` = stretches slower (a joint could not follow, or a reduced-speed zone), ``min`` =
    the lowest speed past the ramps (m/s)."""
    from core.cycle_time import process_speed_profile, runs
    from doc.cycle import cycle_settings

    cs = cycle_settings(doc)
    S, t = out.plan.samples, out.times
    tot = held = 0.0
    dips, low = 0, cs.process_speed
    if len(t) != len(S):
        return {"held": 1.0, "dips": 0, "min": low}
    for kind, i0, i1 in runs(S):
        if kind != "process":
            continue
        run = S[i0 : i1 + 1]
        P = np.array([s.T_part_tcp[:3, 3] for s in run])
        L = float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum())
        pr = process_speed_profile(run, t[i0 : i1 + 1], cs)
        tot, held, dips, low = tot + L, held + pr["held"] * L, dips + pr["dips"], min(low, pr["min"])
    return {"held": held / tot if tot > 0 else 1.0, "dips": dips, "min": low}


def _score(plan, cycle: dict) -> tuple:
    bad = sum(v for k, v in plan.counts().items() if k != "reconfigure")
    return (bad, round(float(cycle["total"]), 3))


def user_frames_csv(doc, sol) -> tuple[str, str]:
    """(CSV text, convention): robot base -> part frame per stop of ``sol`` in the robot's frame
    convention (core.userframe: UR rotation vector, FANUC W P R, plus the rotation matrix)."""
    from core.userframe import userframe_csv, userframe_rows

    conv = doc.robot_model().spec.frame_convention
    rows = userframe_rows(sol, doc.get("axis"), doc.T_world_base(), doc.T_world_part(), conv)
    return userframe_csv(rows, conv), conv


def build_paths(doc, sol, results, settings: PathSettings | None = None, progress=None, cancelled=None):
    """The paths of plan ``sol`` (``results``: its point results). Raises ValueError with the
    reason when it cannot build; ``core.paths`` raises CancelledError on cancel."""
    from core.export import station_pose
    from core.home_search import blocked_stops, pick_home
    from core.motion_check import check_moves
    from core.path_spin import allowed_from, plan_needs_spin
    from core.paths import trace
    from core.robot import Robot

    settings = settings or PathSettings()
    reason = why_not_paths(doc, sol, results)
    if reason:
        raise ValueError(reason)
    if settings.coordinated:
        from core.coordinated import KINDS

        b = doc.get("axis")
        if b.mode != "movable" or b.carrier not in KINDS:
            raise ValueError("Coordinated motion needs a rail or a gantry.")
    say = progress or (lambda f: None)
    robot = Robot(doc.robot_model().spec)
    checker = build_checker(doc, robot, sites(doc))
    pts = {p.id: (np.array(p.p, float), np.array(p.n, float)) for p in doc.get("targets").points}
    poses = [station_pose(doc.get("axis"), st, doc.T_world_base()) for st in sol.stations]
    mesh = doc.part_mesh()
    tkey = targets_key(doc)
    step = settings.step_mm / 1000
    carrier_path = _carrier_path(doc, sol, max(step, 0.05), checker) if settings.drive else None
    pattern, pattern_of = _patterns(doc, settings)
    home_q, home_note = pick_home(checker, doc.home_q(), sol, results, poses)
    home = home_q if settings.home else None
    if carrier_path is not None:  # the arm held at home unless the call gives arm_q (v1 _carrier_path)
        raw = carrier_path
        carrier_path = lambda a, b, arm_q=None: raw(a, b, home if arm_q is None else arm_q)  # noqa: E731
    group_of = {p.id: p.group for p in doc.get("targets").points}
    kw = dict(
        step=step,
        jump_deg=settings.jump_deg,
        cancelled=cancelled,
        progress=say,
        pattern=pattern,
        lift=settings.lift_mm / 1000,
        home=home,
        carrier_path=carrier_path,
        group_of=group_of,
        park=None if home is not None else home_q,
        order=settings.order,
        cycle=None,
        between=settings.between,
        smooth=settings.smooth,
        pattern_of=pattern_of,
        direction=_direction(doc),
    )

    def checked(p):
        if settings.shortcut and settings.between != "home":  # "via home" is asked for: keep it
            _shortcut(checker, p, poses)
        if settings.motion_check:
            say(1.0)
            check_moves(checker, p, cancelled=cancelled)
        return p

    timing = settings.timing
    if settings.coordinated:
        from core.coordinated import trace_coordinated

        plan = checked(
            trace_coordinated(
                checker,
                mesh,
                sol,
                results,
                pts,
                doc.carrier(),
                doc.T_world_part(),
                step=step,
                jump_deg=settings.jump_deg,
                pattern=pattern,
                home=home,
                group_of=group_of,
            )
        )
        blocked = blocked_stops(checker, home, plan.stations)
        times: list = []
        cycle = cycle_of(doc, plan, times, timing)
        return PathOutcome(plan, cycle, times, home_q, home_note, sol.key, tkey, None, blocked)
    spin = None
    if settings.spin_opt:
        groups = {g.name: g for g in doc.get("targets").groups}
        spin = allowed_from(groups, results, group_of)
    plan = checked(trace(checker, mesh, sol, results, pts, poses, **kw))
    spin_used = None
    if spin is not None and not plan_needs_spin(plan, checker.lo, checker.hi):
        spin, spin_used = None, False
    if spin is not None:
        alt = checked(trace(checker, mesh, sol, results, pts, poses, **kw, spin=spin))
        better = _score(alt, cycle_of(doc, alt, timing=timing)) < _score(
            plan, cycle_of(doc, plan, timing=timing)
        )
        plan, spin_used = (alt, True) if better else (plan, False)
    blocked = blocked_stops(checker, home, plan.stations)
    times: list = []
    cycle = cycle_of(doc, plan, times, timing)
    return PathOutcome(plan, cycle, times, home_q, home_note, sol.key, tkey, spin_used, blocked)
