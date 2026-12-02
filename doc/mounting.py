"""Mounting options (v2 design 7.6): where and how the robot base stands, and an end effector put
on the flange by one of its STEP datums."""

from __future__ import annotations

import numpy as np

from core.schema import EndEffector, Pose
from core.snap import FLIP
from core.transforms import matrix_to_pose

MOUNTS = ("floor", "wall", "ceiling", "angled", "pedestal", "axis")
LABELS = {
    "floor": "Floor",
    "wall": "Wall",
    "ceiling": "Ceiling (inverted)",
    "angled": "Angled plate",
    "pedestal": "Pedestal / riser",
    "axis": "On the external axis",
}


def robot_pose(
    mount: str, xyz=(0.0, 0.0, 0.0), yaw_deg: float = 0.0, angle_deg: float = 0.0, height: float = 0.7
) -> Pose:
    """The robot base pose (world) for ``mount`` at ``xyz``: floor z up; wall: base z along the
    wall normal (+x turned by ``yaw``); ceiling: upside down; angled: tilted by ``angle`` about
    the base y; pedestal: floor pose raised by ``height``. ``axis`` is set by the carrier."""
    x, y, z = (float(v) for v in xyz)
    yaw = np.radians(yaw_deg)
    if mount in ("floor", "axis"):
        return Pose(xyz=(x, y, z), rpy=(0.0, 0.0, yaw))
    if mount == "pedestal":
        return Pose(xyz=(x, y, z + height), rpy=(0.0, 0.0, yaw))
    if mount == "ceiling":
        return Pose(xyz=(x, y, z), rpy=(np.pi, 0.0, yaw))
    if mount == "wall":
        return Pose(xyz=(x, y, z), rpy=(0.0, np.pi / 2, yaw))
    if mount == "angled":
        return Pose(xyz=(x, y, z), rpy=(0.0, np.radians(angle_deg), yaw))
    raise ValueError(f"unknown mount {mount!r}")


def tool_on_datum(ee: EndEffector, T_head_datum: np.ndarray, flip: bool = False) -> EndEffector:
    """The tool with ``T_flange_mount`` set so the datum (head frame) lands on the flange; ``flip``
    when the datum's z points into the robot."""
    T = np.asarray(T_head_datum, float) @ (FLIP if flip else np.eye(4))
    return ee.model_copy(update={"T_flange_mount": matrix_to_pose(np.linalg.inv(T))})
