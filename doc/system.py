"""Robot systems as lists of degrees of freedom (v2 design 6.8a).

Every system is the arm plus DOFs, each with a range and *when it may change*: fixed for the job
(one value chosen in the range, then kept: a pedestal height), per station (changes between
stations: rail position, mobile x / y / heading, a separate lift) or during motion (moves with
the arm: an integrated lift, a coordinated rail or gantry).

The carrier itself stays v1's ``Base`` (bodies, travel ranges, mount), so v1's planners and
collision checks keep working; what ``Base`` has no field for (drive type, lift type, when each DOF
may change, the Z range of a fixed height) is ``SystemSettings``, a document item saved in
``rso2.json``. ``make_base`` builds each system's carrier from the shapes of v1's examples.
"""

from __future__ import annotations

import math
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator

from core.carrier import Carrier
from core.schema import Base, CarrierJoints, Pose, Primitive, Standoffs

SYSTEMS = ("static", "pedestal", "rail", "floor_xy", "gantry", "mobile", "mobile_lift")
LABELS = {
    "static": "Static arm (floor, wall, ceiling)",
    "pedestal": "Arm on a pedestal / riser",
    "rail": "Arm on a rail (1 axis)",
    "floor_xy": "Floor X-Y axis (2-axis rail)",
    "gantry": "Overhead gantry",
    "mobile": "Mobile base",
    "mobile_lift": "Mobile base with lift",
}
WHEN = ("fixed", "station", "motion")
WHEN_LABELS = {"fixed": "Fixed for the job", "station": "Per station", "motion": "During motion"}
MOBILE = ("mobile", "mobile_lift")
END_STOP = 0.05


class Dof(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    label: str
    kind: Literal["linear", "rotary"]
    lo: float  # m, or deg for rotary
    hi: float
    when: str
    editable_when: bool


class SystemSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal[SYSTEMS] = "static"  # type: ignore[valid-type]
    drive: Literal["omni", "diff"] = "omni"  # mobile: how the base moves between stations
    lift: Literal["integrated", "separate"] = "separate"
    z_range: tuple[float, float] | None = None  # mount height range (m); None: the current height
    when: dict[str, Literal["fixed", "station", "motion"]] = Field(default_factory=dict)
    # rail / gantry: lengthen the axis to the part before planning (GitHub #14, doc.axis_length)
    adaptive_length: bool = False

    @field_validator("z_range")
    @classmethod
    def _z(cls, v):
        if v is not None:
            _check(*v)
        return v


def _check(lo: float, hi: float) -> None:
    if not (math.isfinite(lo) and math.isfinite(hi)):
        raise ValueError("range values must be numbers")
    if lo > hi:
        raise ValueError(f"the minimum ({lo:g}) is larger than the maximum ({hi:g})")


# --- carriers (shapes of v1 scripts/make_examples.py) -------------------------------------------


def _length(travel: tuple[float, float], half_carriage: float) -> float:
    return round(2 * (max(abs(travel[0]), abs(travel[1])) + half_carriage + END_STOP), 6)


def _wheels() -> list[Primitive]:
    w = dict(shape="cylinder", radius=0.1, height=0.08)
    return [
        Primitive(name=f"wheel_{t}", pose=Pose(xyz=(x, y, 0.1), rpy=(np.pi / 2, 0, 0)), **w)
        for t, x, y in (("fl", 0.45, 0.39), ("fr", 0.45, -0.31), ("rl", -0.45, 0.39), ("rr", -0.45, -0.31))
    ]


STANDOFFS = Standoffs(carrier_part_min=0.3, carrier_part_preferred=0.4, carrier_env_min=0.1)


def make_base(
    kind: str,
    travel_x: tuple[float, float] | None = None,
    travel_y: tuple[float, float] | None = None,
    height: float | None = None,
    lift: tuple[float, float] = (0.0, 1.0),
) -> Base:
    """The carrier of system ``kind`` (travel ranges in m; ``height``: the mount height)."""
    if kind == "static":
        return Base()
    if kind == "pedestal":
        h = 0.7 if height is None else height
        return Base(
            carrier="pedestal",
            bodies=[Primitive(name="pedestal", shape="cylinder", radius=0.2, height=h)],
            T_mount=Pose(xyz=(0, 0, h)),
        )
    if kind == "rail":
        tx = travel_x or (-3.0, 3.0)
        return Base(
            mode="movable",
            carrier="rail",
            pose=Pose(xyz=(0.0, 0.15, 0.0)),
            bodies=[
                Primitive(name="track", shape="box", size=(6.6, 0.3, 0.1), attach="fixed", stretch="x"),
                Primitive(name="carriage", shape="box", size=(0.5, 0.5, 0.15), pose=Pose(xyz=(0, 0, 0.1))),
                Primitive(
                    name="riser", shape="cylinder", radius=0.15, height=0.45, pose=Pose(xyz=(0, 0, 0.25))
                ),
            ],
            T_mount=Pose(xyz=(0.0, 0.0, 0.7 if height is None else height)),
            joints=CarrierJoints(x=tx),
            axis_length_m={"x": _length(tx, 0.25)},
            standoff_m=STANDOFFS,
        )
    if kind == "floor_xy":
        tx, ty = travel_x or (-2.8, 2.8), travel_y or (-0.35, 0.35)
        rails = [
            Primitive(
                name=f"x_rail_{t}",
                shape="box",
                size=(6.1, 0.15, 0.08),
                pose=Pose(xyz=(0, y, 0)),
                attach="fixed",
                stretch="x",
            )
            for t, y in (("a", -0.75), ("b", 0.75))
        ]
        return Base(
            mode="movable",
            carrier="gantry",
            pose=Pose(xyz=(0.0, -1.4, 0.0)),
            bodies=[
                *rails,
                Primitive(
                    name="bridge",
                    shape="box",
                    size=(0.3, 1.8, 0.1),
                    pose=Pose(xyz=(0, 0, 0.08)),
                    attach="x_axis",
                ),
                Primitive(name="carriage", shape="box", size=(0.4, 0.5, 0.12), pose=Pose(xyz=(0, 0, 0.18))),
                Primitive(
                    name="riser", shape="cylinder", radius=0.15, height=0.48, pose=Pose(xyz=(0, 0, 0.30))
                ),
            ],
            T_mount=Pose(xyz=(0.0, 0.0, 0.78 if height is None else height)),
            joints=CarrierJoints(x=tx, y=ty),
            axis_length_m={"x": _length(tx, 0.2)},
            standoff_m=STANDOFFS,
        )
    if kind == "gantry":
        tx, ty = travel_x or (-2.4, 2.4), travel_y or (-1.4, 1.4)
        lx, ly = _length(tx, 0.25), _length(ty, 0.25)
        posts = [
            Primitive(
                name=f"post_{i}",
                shape="box",
                size=(0.2, 0.2, 4.4),
                pose=Pose(xyz=(x, y, -4.4)),
                attach="fixed",
            )
            for i, (x, y) in enumerate(
                (
                    (-lx / 2 + 0.1, -ly / 2 - 0.1),
                    (lx / 2 - 0.1, -ly / 2 - 0.1),
                    (-lx / 2 + 0.1, ly / 2 + 0.1),
                    (lx / 2 - 0.1, ly / 2 + 0.1),
                )
            )
        ]
        beams = [
            Primitive(
                name=f"beam_{t}",
                shape="box",
                size=(lx, 0.2, 0.25),
                pose=Pose(xyz=(0, y, 0.0)),
                attach="fixed",
                stretch="x",
            )
            for t, y in (("a", -ly / 2 - 0.1), ("b", ly / 2 + 0.1))
        ]
        drop = 0.85 if height is None else -height
        return Base(
            mode="movable",
            carrier="gantry",
            pose=Pose(xyz=(0.0, 0.0, 4.4)),
            bodies=[
                *posts,
                *beams,
                Primitive(name="bridge", shape="box", size=(0.3, ly, 0.25), attach="x_axis", stretch="y"),
                Primitive(name="carriage", shape="box", size=(0.5, 0.5, 0.25), pose=Pose(xyz=(0, 0, -0.25))),
                Primitive(
                    name="drop",
                    shape="cylinder",
                    radius=0.12,
                    height=max(drop - 0.25, 0.05),
                    pose=Pose(xyz=(0, 0, -drop)),
                ),
            ],
            T_mount=Pose(xyz=(0.0, 0.0, -drop), rpy=(np.pi, 0.0, 0.0)),
            joints=CarrierJoints(x=tx, y=ty),
            axis_length_m={"x": lx, "y": ly},
            standoff_m=STANDOFFS,
        )
    if kind in MOBILE:
        tx, ty = travel_x or (-4.0, 4.0), travel_y or (-4.0, 4.0)
        bodies = [
            *_wheels(),
            Primitive(name="chassis", shape="box", size=(1.1, 0.7, 0.3), pose=Pose(xyz=(0, 0, 0.1))),
            Primitive(name="battery", shape="box", size=(0.35, 0.5, 0.2), pose=Pose(xyz=(-0.3, 0, 0.4))),
        ]
        if kind == "mobile":
            bodies.append(
                Primitive(
                    name="column", shape="cylinder", radius=0.16, height=0.3, pose=Pose(xyz=(0.2, 0, 0.4))
                )
            )
        else:
            bodies += [
                Primitive(name="mast", shape="box", size=(0.25, 0.3, 0.3), pose=Pose(xyz=(0.2, 0, 0.4))),
                Primitive(
                    name="lift_stage",
                    shape="cylinder",
                    radius=0.11,
                    height=1.0,
                    pose=Pose(xyz=(0.2, 0, -0.3)),
                    attach="lift",
                ),
            ]
        return Base(
            mode="movable",
            carrier="mobile",
            bodies=bodies,
            T_mount=Pose(xyz=(0.2, 0.0, 0.7)),
            joints=CarrierJoints(
                x=tx, y=ty, yaw_deg=(-180.0, 180.0), lift=tuple(lift) if kind == "mobile_lift" else None
            ),
            standoff_m=Standoffs(carrier_part_min=0.3, carrier_part_preferred=0.5, carrier_env_min=0.1),
            localization_m=0.01,
            localization_deg=1.0,
            facing="front",
            fixed_standoff_m=0.4,
        )
    raise ValueError(f"unknown system {kind!r}; one of {', '.join(SYSTEMS)}")


MOBILE_CLEAR_M = 1.0  # beyond the robot's reach: the chassis and the standoff to the part


def mobile_area(base: Base, part_box: np.ndarray, reach: float) -> Base:
    """A mobile base drives anywhere (GitHub #14): its x / y travel (base frame) covers the
    part's world-xy box ``part_box`` (lo, hi) widened by ``reach`` + MOBILE_CLEAR_M on every side,
    and at least the range set before (the jog area). Other carriers are returned unchanged."""
    if base.carrier != "mobile" or base.mode != "movable" or part_box is None:
        return base
    from core.transforms import pose_to_matrix

    T = pose_to_matrix(base.pose)
    m = float(reach) + MOBILE_CLEAR_M
    lo, hi = np.asarray(part_box[0], float) - m, np.asarray(part_box[1], float) + m
    corners = np.array([[x, y, 0.0, 1.0] for x in (lo[0], hi[0]) for y in (lo[1], hi[1])])
    local = corners @ np.linalg.inv(T).T
    j = base.joints
    x = (min(local[:, 0].min(), j.x[0]), max(local[:, 0].max(), j.x[1]))
    y = (min(local[:, 1].min(), j.y[0]), max(local[:, 1].max(), j.y[1]))
    joints = j.model_copy(update={"x": tuple(map(float, x)), "y": tuple(map(float, y))})
    return base.model_copy(update={"joints": joints})


def base_pose_on(base: Base) -> np.ndarray:
    """World pose of the robot base on the carriage, the axes mid-travel."""
    from core.carrier import Carrier

    c = Carrier(base)
    mid = {n: float((lo + hi) / 2) for n, (lo, hi) in zip(c.dofs, c.bounds, strict=True)}
    return c.T_world_base(mid)


def infer_settings(base: Base) -> SystemSettings:
    """Settings for a carrier made without them (v1 projects)."""
    if base.mode != "movable":
        kind = "pedestal" if base.carrier == "pedestal" or base.bodies else "static"
    elif base.carrier == "rail":
        kind = "rail"
    elif base.carrier == "gantry":
        kind = "gantry" if abs(abs(base.T_mount.rpy[0]) - np.pi) < 1e-6 else "floor_xy"
    elif base.carrier == "mobile":
        kind = "mobile_lift" if base.joints.lift is not None else "mobile"
    else:
        kind = "static"
    return SystemSettings(kind=kind)


# --- DOFs -------------------------------------------------------------------------------------


def _names(base: Base, s: SystemSettings) -> list[str]:
    k = s.kind
    names = {"rail": ["x"], "floor_xy": ["x", "y"], "gantry": ["x", "y"], "mobile": ["x", "y", "yaw"]}.get(
        "mobile" if k in MOBILE else k, []
    )
    if k in MOBILE and base.joints.lift is not None:
        names = [*names, "lift"]
    if k == "pedestal" or (s.z_range is not None and k not in MOBILE and k != "static"):
        names = [*names, "z"]
    return names


def dof_list(base: Base, s: SystemSettings) -> list[Dof]:
    j = base.joints
    out = []
    for n in _names(base, s):
        if n == "z":
            h = float(base.T_mount.xyz[2])
            lo, hi = s.z_range if s.z_range is not None else (h, h)
            out.append(
                Dof(
                    name=n,
                    label="Mount height",
                    kind="linear",
                    lo=lo,
                    hi=hi,
                    when=s.when.get("z", "fixed"),
                    editable_when=True,
                )
            )
        elif n == "yaw":
            lo, hi = j.yaw_deg or (-180.0, 180.0)
            out.append(
                Dof(name=n, label="Heading", kind="rotary", lo=lo, hi=hi, when="station", editable_when=False)
            )
        elif n == "lift":
            when = "motion" if s.lift == "integrated" else "station"
            out.append(
                Dof(
                    name=n,
                    label="Lift",
                    kind="linear",
                    lo=j.lift[0],
                    hi=j.lift[1],
                    when=when,
                    editable_when=True,
                )
            )
        else:
            rng = getattr(j, n)
            mobile = s.kind in MOBILE
            out.append(
                Dof(
                    name=n,
                    label=n.upper() if not (s.kind == "rail") else "Rail",
                    kind="linear",
                    lo=rng[0],
                    hi=rng[1],
                    when="station" if mobile else s.when.get(n, "station"),
                    editable_when=not mobile,
                )
            )
    return out


def set_range(base: Base, s: SystemSettings, name: str, lo: float, hi: float) -> tuple[Base, SystemSettings]:
    """New (base, settings) with DOF ``name`` ranging lo..hi (m; deg for the heading)."""
    lo, hi = float(lo), float(hi)
    _check(lo, hi)
    if name not in _names(base, s) and not (name == "z" and s.kind not in MOBILE and s.kind != "static"):
        raise ValueError(f"this system has no {name} axis")
    if name == "z":
        return base, s.model_copy(update={"z_range": (lo, hi)})
    field = {"yaw": "yaw_deg"}.get(name, name)
    joints = base.joints.model_copy(update={field: (lo, hi)})
    update: dict = {"joints": joints}
    if name in ("x", "y") and name in base.axis_length_m and not base.manual_travel:
        half = {"rail": 0.25, "floor_xy": 0.2, "gantry": 0.25}.get(s.kind, 0.25)
        update["axis_length_m"] = {**base.axis_length_m, name: _length((lo, hi), half)}
    return Base.model_validate({**base.model_dump(), **{k: v for k, v in update.items()}}), s


def set_when(s: SystemSettings, name: str, when: str) -> SystemSettings:
    if when not in WHEN:
        raise ValueError(f"when must be one of {', '.join(WHEN)}")
    if s.kind in MOBILE and name in ("x", "y", "yaw"):
        raise ValueError("a mobile base moves between stations only")
    if name == "lift":
        if when == "fixed":
            raise ValueError("a lift moves per station (separate) or during motion (integrated)")
        return s.model_copy(update={"lift": "integrated" if when == "motion" else "separate"})
    return s.model_copy(update={"when": {**s.when, name: when}})


# --- fixed DOFs, drive -------------------------------------------------------------------------


def apply_z(base: Base, robot, s: SystemSettings, z: float):
    """(base, robot) with the mount at height ``z`` (m): a fixed base's robot z (a pedestal of that
    height under it); a carrier's ``T_mount`` z, the robot re-seated on the carriage."""
    from core.transforms import matrix_to_pose, pose_to_matrix

    z = float(z)
    if s.kind in MOBILE:
        raise ValueError("a mobile base has no mount height to choose (a lift raises the arm)")
    if base.mode != "movable":
        if s.kind == "pedestal":
            base = make_base("pedestal", height=z)
        if robot is not None:
            x, y, _ = robot.base_pose.xyz
            robot = robot.model_copy(
                update={"base_pose": robot.base_pose.model_copy(update={"xyz": (x, y, z)})}
            )
        return base, robot
    old = Carrier(base)
    mount = base.T_mount.model_copy(update={"xyz": (*base.T_mount.xyz[:2], z)})
    new_base = base.model_copy(update={"T_mount": mount})
    if robot is not None:
        v = old.clip(old.values_for_base(pose_to_matrix(robot.base_pose)))
        robot = robot.model_copy(update={"base_pose": matrix_to_pose(Carrier(new_base).T_world_base(v))})
    return new_base, robot


TURN_M_PER_RAD = 0.3  # a differential-drive base: one radian of turning costs as much as 0.3 m of driving


def _wrap(a: float) -> float:
    return float((a + np.pi) % (2 * np.pi) - np.pi)


class DiffDriveCarrier(Carrier):
    """A differential-drive mobile base: between stops it turns, drives straight (forward or
    backward), turns (design 6.8a); reach at a stop is the same as an omni base."""

    def travel(self, a: dict, b: dict) -> float:
        d = float(np.hypot(b["x"] - a["x"], b["y"] - a["y"]))
        if d < 1e-9:
            turn = abs(_wrap(b["yaw"] - a["yaw"]))
        else:
            h = float(np.arctan2(b["y"] - a["y"], b["x"] - a["x"]))
            turn = min(abs(_wrap(hh - a["yaw"])) + abs(_wrap(b["yaw"] - hh)) for hh in (h, h + np.pi))
        out = d + TURN_M_PER_RAD * turn
        if "lift" in a and "lift" in b:
            out = max(out, abs(a["lift"] - b["lift"]))
        return out
