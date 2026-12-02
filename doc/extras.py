"""Project items kept beside the project (design 7.7-7.9), like ``system``: the tool changer, the
controller feedback and the station markers. Each is a pydantic model with defaults, so a project
without them reads as the defaults."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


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


EXTRAS: dict[str, type[_Item]] = {"changer": ChangerSettings, "feedback": Feedback, "markers": MarkerSettings}
PLAN_INPUTS = ("changer", "feedback")  # extras a plan depends on
