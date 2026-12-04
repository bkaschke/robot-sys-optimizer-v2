"""Find the rail / gantry position (phase 13; user, 2026-12-02: "is there also a way to find a ...
rail position, gantry position?"). Candidate carrier frames around the part are scored like the
planner's first step (opt.frame_place.rank_frames: targets covered, stops needed); the best few
distinct ones are planned in full and returned best first. The project is not changed."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

CARRIERS = ("rail", "gantry")


@dataclass
class FrameRow:
    text: str
    base: object  # core.schema.Base
    robot: object  # the project's robot item seated on this frame
    uncovered: int = 0
    stops_est: int = 0
    stations: int = 0
    reached: int = 0
    total: int = 0
    cost: float = float("inf")
    own: bool = False
    error: str = ""
    plans: list = field(default_factory=list)  # (Solution, results), best first
    short: int = 0  # unreached points the axis length leaves out (GitHub #14)
    lengthened: bool = False  # Adaptive length lengthened this frame's axis


def why_not_frames(doc) -> str | None:
    """Why the search cannot run on ``doc`` (None: it can)."""
    from doc.plan import why_not

    if doc is None:
        return "Open a project first."
    b = doc.get("axis")
    if b is None or b.mode != "movable" or b.carrier not in CARRIERS:
        return "Finding a position needs a rail or gantry (Setup ▸ External axis)."
    return why_not(doc)


def seat(doc, base):
    """The project's robot item re-seated on carrier ``base`` (nearest carriage position)."""
    from core.carrier import Carrier
    from core.transforms import matrix_to_pose, pose_to_matrix

    robot = doc.get("robot")
    c = Carrier(base)
    v = c.clip(c.values_for_base(pose_to_matrix(robot.base_pose)))
    return robot.model_copy(update={"base_pose": matrix_to_pose(c.T_world_base(v))})


def with_frame_doc(doc, base, robot):
    from doc.document import Document
    from doc.extras import EXTRAS

    project = doc.project.model_copy(update={"axis": base, "robot": robot, "results": []})
    extras = {k: doc.get(k) for k in EXTRAS}
    return Document(project, doc.folder, None, doc.get("features"), doc.get("system"), extras)


def find_frames(
    doc,
    settings=None,
    preset: str = "quick",
    progress: Callable[[str, float], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> list[FrameRow]:
    from core.robot import Robot
    from core.standoff import footprint
    from doc.axis_length import adapted, short_ids
    from doc.plan import PlanRequest, obstacles, plan, world_targets
    from opt.frame_place import FrameSettings, frame_text, pick_top, rank_frames
    from opt.reachability import map_for_tcps

    reason = why_not_frames(doc)
    if reason:
        raise ValueError(reason)
    st = settings or FrameSettings()
    say = progress or (lambda m, f: None)
    stop = cancelled or (lambda: False)
    ee = doc.get("tool")
    say("loading reachability map", 0.0)
    rmap = map_for_tcps(
        Robot(doc.robot_model().spec),
        doc.tool_model(),
        [c.name for c in ee.tcps],
        cancelled=stop,
        any_offset=ee.extension.type in ("pose", "bent2"),
    )
    mesh, Tp = doc.part_mesh(), doc.T_world_part()
    ranked = rank_frames(
        doc.get("axis"),
        rmap,
        world_targets(doc),
        mesh,
        Tp,
        footprint(mesh, Tp),
        st,
        resolve=doc.resolve,
        obstacles=obstacles(doc),
        progress=lambda m, f: say(f"scoring frames: {m}", 0.6 * f),
        cancelled=stop,
    )
    good = pick_top(ranked, st.top, st.distinct_m)
    total = len(doc.get("targets").points)
    rows = []
    for n, f in enumerate(good):
        if stop():
            break
        text = frame_text(f)
        say(f"planning frame {n + 1} / {len(good)}: {text}", 0.6 + 0.4 * n / max(len(good), 1))
        robot = seat(doc, f.base)
        row = FrameRow(text, f.base, robot, f.uncovered, f.stops, total=total, own=f.own)
        try:
            fdoc = with_frame_doc(doc, f.base, robot)
            longer = adapted(fdoc)  # Adaptive length: this frame's axis lengthened to the part
            if longer is not None:
                row.base = longer[0]
                row.robot = seat(doc, row.base)
                row.lengthened = True
                fdoc = with_frame_doc(doc, row.base, row.robot)
            out = plan(fdoc, PlanRequest(preset=preset), None, stop)
            if out.plans:
                row.plans = list(out.plans)
                best = out.plans[0][0]
                row.stations, row.reached = len(best.stations), len(best.assignment)
                row.cost = float(best.cost)
                row.short = len(short_ids(fdoc, best.unreached)) if longer is None else 0
            else:
                row.error = out.status or "no plan"
        except Exception as e:  # noqa: BLE001 - one frame failing is a row
            row.error = f"{type(e).__name__}: {e}"
        rows.append(row)
    ok = sorted((r for r in rows if not r.error), key=lambda r: (-r.reached, r.cost))
    return ok + [r for r in rows if r.error]


def use_frame(doc, row: FrameRow) -> dict:
    """Items to set (one undo step): the frame, the robot seated on it and the frame's plans."""
    return {"axis": row.base, "robot": row.robot, "results": [sol for sol, _ in row.plans]}
