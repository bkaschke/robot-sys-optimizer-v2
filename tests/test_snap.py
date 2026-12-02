"""Snap to a datum and mounting poses (design 7.6)."""

from pathlib import Path

import numpy as np
import pytest

from core.snap import FLIP, face_frames, snap
from core.step_faces import load_step
from core.transforms import pose_to_matrix
from doc.mounting import MOUNTS, robot_pose, tool_on_datum

MANDRELS = Path(__file__).resolve().parents[1] / "assets" / "parts" / "mandrels"


def _T(xyz=(0, 0, 0), rz=0.0):
    c, s = np.cos(rz), np.sin(rz)
    T = np.eye(4)
    T[:3, :3] = [[c, -s, 0], [s, c, 0], [0, 0, 1]]
    T[:3, 3] = xyz
    return T


def test_snap_lands_frame():
    T_item = _T((1, 2, 0), 0.3)
    T_src = T_item @ _T((0.5, 0, 0.1))  # a corner frame on the item
    T_dst = _T((4, -1, 2), -1.0)
    new = snap(T_item, T_src, T_dst)
    assert np.allclose(new @ np.linalg.inv(T_item) @ T_src, T_dst)
    flipped = snap(T_item, T_src, T_dst, flip=True)
    landed = flipped @ np.linalg.inv(T_item) @ T_src
    assert np.allclose(landed[:3, 3], T_dst[:3, 3])
    assert np.allclose(landed[:3, 2], -T_dst[:3, 2])
    assert np.linalg.det(flipped[:3, :3]) == pytest.approx(1.0)


def test_face_frames_of_step():
    sm = load_step(MANDRELS / "spar.step")
    frames = face_frames(sm.mesh, sm.face_of)
    assert len(frames) == sm.n_faces
    top = max(frames, key=lambda f: f[1][2, 3])
    assert top[1][2, 2] > 0.9  # the top face's frame looks up
    for _name, T in frames:
        assert np.linalg.det(T[:3, :3]) == pytest.approx(1.0)


def test_robot_poses():
    assert set(MOUNTS) >= {"floor", "wall", "ceiling", "angled", "pedestal", "axis"}
    z = lambda p: pose_to_matrix(p)[:3, 2]  # noqa: E731
    assert np.allclose(z(robot_pose("floor", (1, 2, 0))), (0, 0, 1))
    assert np.allclose(z(robot_pose("ceiling", (0, 0, 3))), (0, 0, -1))
    assert np.allclose(z(robot_pose("wall", (0, 0, 1))), (1, 0, 0))
    assert np.allclose(z(robot_pose("wall", (0, 0, 1), yaw_deg=90)), (0, 1, 0), atol=1e-9)
    a = z(robot_pose("angled", (0, 0, 0), angle_deg=30))
    assert np.degrees(np.arccos(a[2])) == pytest.approx(30)
    assert pose_to_matrix(robot_pose("pedestal", (0, 0, 0), height=0.9))[2, 3] == pytest.approx(0.9)


def test_tool_on_datum(tmp_path):
    from core.step_datums import read_datums
    from core.tool_import import mesh_tool_ee
    from tests.step_fixture import probe_step

    ds = {d.name: d.T for d in read_datums(probe_step(tmp_path).read_text())}
    ee = tool_on_datum(mesh_tool_ee("probe", "probe.urdf"), ds["CSYS_FLANGE"], flip=True)
    T = pose_to_matrix(ee.T_flange_mount)
    assert np.allclose(T[:3, 3], (0, 0, 0.01), atol=1e-9)  # the plate bottom on the flange
    assert np.allclose(T[:3, 2], (0, 0, 1))
    assert np.allclose(FLIP @ FLIP, np.eye(4))
