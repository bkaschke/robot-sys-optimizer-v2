"""Project items kept beside the project (design 7.7-7.9), like ``system``: the tool changer, the
controller feedback and the station markers. Each is a pydantic model with defaults, so a project
without them reads as the defaults."""

from __future__ import annotations

from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator


class _Item(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ChangerSettings(_Item):
    """Tools the robot can change to (besides the project's tool), which tools may do each target
    group (empty: any), the tool rack's world position and the time of one change."""

    tools: list[str] = Field(default_factory=list)
    allowed: dict[str, list[str]] = Field(default_factory=dict)
    rack_xyz: tuple[float, float, float] = (0.0, 0.0, 0.0)
    change_s: float = Field(default=15.0, ge=0)


class FeedbackRow(_Item):
    station: int = Field(ge=0)  # 0-based station index of the plan the reach test came from
    target: int  # point id
    reached: bool
    reason: str = ""
    q: list[float] | None = None  # measured joints (rad) when the controller gives them


class Feedback(_Item):
    rows: list[FeedbackRow] = Field(default_factory=list)
    source: str = ""  # the imported file's name
    plan: str = ""  # key of the plan the reach test was written for


class MarkerSettings(_Item):
    kind: str = "apriltag_36h11"  # doc.fiducials.KINDS
    size_mm: float = Field(default=150.0, gt=0)
    offset_xy_mm: tuple[float, float] = (0.0, -600.0)  # from the stop, in the base frame
    first_id: int = Field(default=0, ge=0)


class CycleSpeeds(_Item):
    """Speeds the cycle time is worked out with (core.cycle_time.CycleSettings; SI units: rad/s,
    m/s, s). Defaults: UR movej / movel defaults, a 0.5 m/s carrier, 1 s settle per stop."""

    joint_speed: float = Field(default=1.05, gt=0)  # rad/s, capped per joint by the robot's limits
    joint_acc: float = Field(default=1.4, gt=0)  # rad/s^2
    joint_jerk: float = Field(default=10.0, ge=0)  # rad/s^3 (0 = no jerk limit)
    process_speed: float = Field(default=0.1, gt=0)  # m/s along the surface
    approach_speed: float = Field(default=0.25, gt=0)  # m/s lifts, approach / retract
    linear_acc: float = Field(default=1.2, gt=0)  # m/s^2
    carrier_speed: float = Field(default=0.5, gt=0)  # m/s (rad/s for a mobile base's turn)
    carrier_acc: float = Field(default=0.5, gt=0)  # m/s^2
    lift_speed: float = Field(default=0.1, gt=0)  # m/s
    settle_s: float = Field(default=1.0, ge=0)  # per stop, before the arm starts
    # review round 2026-12-02: blend radius of the exported programs (m; 0 = every move stops exactly)
    blend_m: float = Field(default=0.005, ge=0, le=0.2)
    # review round 2026-12-02: process moves at a constant surface speed (False: time-optimal)
    constant_process: bool = True


class BodyGeom(_Item):
    """How one body collides (core.collision_mesh.Geom): auto (reduce large meshes), the visual
    mesh, reduced triangles, convex hull or a wrap (offset shell)."""

    mode: Literal["auto", "visual", "reduce", "hull", "wrap"] = "auto"
    faces: int = Field(default=4000, ge=50)  # target triangles (reduce, wrap, auto)
    wrap_mm: float = Field(default=5.0, ge=0)


class CollisionGeometry(_Item):
    """Collision geometry per body: component ("robot", "tool", "carrier", "part") -> BodyGeom;
    a body not listed uses auto."""

    bodies: dict[str, BodyGeom] = Field(default_factory=dict)


class ViewState(_Item):
    """How the items are drawn (review round 2026-12-02), saved with the project; not a plan
    input. ``opacity``: drawn item -> factor on its normal opacity (0..1); ``frames``: "world",
    "part", "robot" (base), "flange", "tool" (TCP) -> axis length (m) of its coordinate frame
    (absent: hidden)."""

    opacity: dict[str, float] = Field(default_factory=dict)
    frames: dict[str, float] = Field(default_factory=dict)
    show_paths: bool = True  # the built path preview (model tree row "Paths", GitHub #7)


class ConfigRule(_Item):
    """One arm configuration factor (the sign in the solver's label, e.g. ``E+``): ``any`` (free),
    ``preferred`` (a cost: that branch wins when it is feasible) or ``required`` (a rule)."""

    sign: Literal["+", "-"] = "+"
    mode: Literal["any", "preferred", "required"] = "any"


class JointPreference(_Item):
    """Arm configuration preference of the project (review round 2026-12-02): shoulder (S), elbow
    (E) and wrist (W) signs of the IK solver's configuration label. A plan input."""

    shoulder: ConfigRule = ConfigRule()
    elbow: ConfigRule = ConfigRule()
    wrist: ConfigRule = ConfigRule()

    def settings(self) -> tuple[tuple[str, str, str], ...]:
        """(letter, sign, mode) of the factors that are not free: ``CheckSettings.config_pref``."""
        return tuple(
            (k, r.sign, r.mode)
            for k, r in (("S", self.shoulder), ("E", self.elbow), ("W", self.wrist))
            if r.mode != "any"
        )


PLUME_DEFAULT = ((0.1, 0.08), (0.2, 0.15), (0.3, 0.22))  # spray: stand-off (m) -> spray width (m)
AUTO_SHAPE = {"sanding": "disc", "grinding": "disc", "scanning": "fov", "spraying": "plume"}


class Footprint(_Item):
    """What the tool covers on the surface, for the pass / dwell map and drawn on the tool (review
    round 2026-12-02; visual only, not a plan input). ``shape`` "auto" follows the tool's process:
    a disc (sander / grinder pad, ``disc_d_m``), a scanner's field of view (``fov_w_m`` across the
    tool's x, ``fov_d_m`` along its y) or a spray plume: ``plume`` maps the gun's stand-off to the
    spray width, used at ``plume_standoff_m``."""

    shape: Literal["auto", "disc", "fov", "plume"] = "auto"
    disc_d_m: float = Field(default=0.15, gt=0, le=2.0)
    fov_w_m: float = Field(default=0.2, gt=0, le=5.0)
    fov_d_m: float = Field(default=0.15, gt=0, le=5.0)
    plume: list[tuple[float, float]] = Field(default_factory=lambda: list(PLUME_DEFAULT), min_length=1)
    plume_standoff_m: float = Field(default=0.2, gt=0, le=2.0)

    @field_validator("plume")
    @classmethod
    def _plume(cls, v: list[tuple[float, float]]) -> list[tuple[float, float]]:
        if any(s <= 0 or w <= 0 for s, w in v):
            raise ValueError("plume stand-offs and widths must be > 0")
        return sorted((float(s), float(w)) for s, w in v)

    def resolved(self, process: str) -> str:
        """The shape used: ``shape``, or for "auto" the tool's process's (a disc otherwise)."""
        return self.shape if self.shape != "auto" else AUTO_SHAPE.get(process, "disc")

    def width_m(self) -> float:
        """Spray width at the gun's stand-off (linear in the table, held past its ends)."""
        s, w = zip(*self.plume, strict=True)
        return float(np.interp(self.plume_standoff_m, s, w))


EXTRAS: dict[str, type[_Item]] = {
    "changer": ChangerSettings,
    "feedback": Feedback,
    "markers": MarkerSettings,
    "cycle": CycleSpeeds,
    "collision": CollisionGeometry,
    "view": ViewState,
    "joint_pref": JointPreference,
    "footprint": Footprint,
}
PLAN_INPUTS = ("changer", "feedback", "joint_pref")  # extras a plan depends on
