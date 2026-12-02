"""Compare robots on the open project (phase 13; user, 2026-12-02: "is there still a way to compare
robots?"). Each robot replaces the project's robot in a copy of the project (same base / mount,
its own home and limits) and is planned; the project itself is not changed."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class RobotRow:
    robot: str
    stations: int = 0
    reached: int = 0
    total: int = 0
    cost: float = float("inf")
    error: str = ""
    item: object = None  # core.schema.Robot to put in the project
    plans: list = field(default_factory=list)  # (Solution, {point id: PointResult}), best first


def robot_item(doc, name: str):
    """The project's robot item with robot ``name`` (base pose and mount kept)."""
    from core.robot import load_spec

    rs = load_spec(name)
    return doc.get("robot").model_copy(
        update={
            "name": name,
            "urdf": None,
            "flange_link": rs.flange_link,
            "ik": rs.ik,
            "home_deg": None,
            "joint_limits_deg": None,
        }
    )


def with_robot(doc, item):
    """A copy of ``doc`` with robot ``item`` and no plans."""
    from doc.document import Document
    from doc.extras import EXTRAS

    project = doc.project.model_copy(update={"robot": item, "results": []})
    extras = {k: doc.get(k) for k in EXTRAS}
    return Document(project, doc.folder, None, doc.get("features"), doc.get("system"), extras)


def compare_robots(
    doc,
    robots: list[str],
    preset: str = "quick",
    progress: Callable[[str, float], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> list[RobotRow]:
    """Plan the project with each robot; rows best first (most points reached, then cost),
    robots that could not be planned last with their reason."""
    from doc.plan import PlanRequest, plan

    say = progress or (lambda m, f: None)
    stop = cancelled or (lambda: False)
    total = len(doc.get("targets").points)
    rows = []
    for k, name in enumerate(robots):
        if stop():
            break
        row = RobotRow(name, total=total)
        say(f"{name} ({k + 1} of {len(robots)})", k / max(len(robots), 1))
        try:
            row.item = robot_item(doc, name)
            sub = with_robot(doc, row.item)
            out = plan(
                sub,
                PlanRequest(preset=preset),
                lambda m, f, k=k, name=name: say(f"{name}: {m}", (k + f) / len(robots)),
                stop,
            )
            if not out.plans:
                row.error = out.status or "no plan"
            else:
                row.plans = list(out.plans)
                best = out.plans[0][0]
                row.stations, row.reached = len(best.stations), len(best.assignment)
                row.cost = float(best.cost)
        except Exception as e:  # noqa: BLE001 - one robot failing is a row, not the end of the compare
            row.error = f"{type(e).__name__}: {e}"
        rows.append(row)
    ok = sorted((r for r in rows if not r.error), key=lambda r: (-r.reached, r.cost))
    return ok + [r for r in rows if r.error]
