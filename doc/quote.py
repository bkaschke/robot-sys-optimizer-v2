"""The Quote flow (design 7.2): five steps from a part to a PDF, each done or missing something,
said in words a beginner understands; process presets that set a target group's tolerances."""

from __future__ import annotations

from dataclasses import dataclass

from core.process import PRESETS
from core.schema import Targets

STEPS = ("part", "surfaces", "equipment", "run", "paths", "report")
LABELS = {
    "part": "1 Part",
    "surfaces": "2 Surfaces",
    "equipment": "3 Equipment",
    "run": "4 Run",
    "paths": "5 Paths",
    "report": "6 Report",
}
PROCESSES = ("sanding", "scanning", "grinding")
SPACING_MM = {"sanding": 50.0, "scanning": 100.0, "grinding": 25.0}


@dataclass
class StepState:
    step: str
    done: bool
    missing: str = ""
    optional: bool = False  # not asked for by the walkthrough, does not block later steps


def steps(doc, reported: bool = False, paths_built: bool = False) -> list[StepState]:
    p = doc.project
    out = [
        StepState("part", p.part is not None, "Open a STEP or mesh file of the part."),
        StepState(
            "surfaces",
            bool(p.targets.points),
            "Click the faces of the part to work on, choose the process, then Make targets.",
        ),
        StepState(
            "equipment",
            p.robot is not None and p.end_effector is not None,
            "Choose a robot and a tool"
            + ("" if p.robot is None else " (the robot is chosen; pick a tool)")
            + ", and how the robot is carried.",
        ),
        StepState("run", bool(p.results), "Run the planner to find where the robot should stand."),
        StepState(
            "paths",
            paths_built,
            "Optional: build the robot paths (default settings) for a simulated cycle time.",
            optional=True,
        ),
        StepState("report", reported, "Export the PDF report."),
    ]
    for s in out:
        if s.done:
            s.missing = ""
    return out


def first_missing(doc, reported: bool = False) -> StepState | None:
    return next((s for s in steps(doc, reported) if not s.done and not s.optional), None)


def apply_process(targets: Targets, group: str, process: str) -> Targets:
    """``targets`` with group ``group``'s tolerances from the process preset (points kept)."""
    pr = PRESETS[process]
    tol = pr.tolerances
    groups = [
        g.model_copy(
            update={"spin_deg": tol.spin_deg, "tilt_deg": tol.tilt_deg, "standoff_m": tol.standoff_m}
        )
        if g.name == group
        else g
        for g in targets.groups
    ]
    return Targets(groups=groups, points=targets.points)
