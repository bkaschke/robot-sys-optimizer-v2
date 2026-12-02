"""Snap to a datum (v2 design 7.6): move an item so a frame on it lands on a target frame, like a
CAD mate. Source / target frames: named STEP datums (``core.step_datums``), B-rep face frames
(``face_frames``), the floor, a carriage mount.
"""

from __future__ import annotations

import numpy as np

FLIP = np.diag([1.0, -1.0, -1.0, 1.0])  # 180 deg about x: z reversed, x kept


def snap(
    T_world_item: np.ndarray, T_world_src: np.ndarray, T_world_dst: np.ndarray, flip: bool = False
) -> np.ndarray:
    """The item's new pose: ``src`` (a frame rigidly on the item) lands on ``dst``. ``flip``
    lands it turned 180 deg about its x (z against z: face to face)."""
    T_src_item = np.linalg.inv(np.asarray(T_world_src, float)) @ np.asarray(T_world_item, float)
    T_dst = np.asarray(T_world_dst, float) @ (FLIP if flip else np.eye(4))
    return T_dst @ T_src_item


def face_frames(mesh, face_of: np.ndarray) -> list[tuple[str, np.ndarray]]:
    """One frame per B-rep face: origin at its area-weighted centre (on the surface: the triangle
    centre nearest it), z along its mean normal."""
    area = mesh.area_faces
    C = mesh.triangles_center
    N = mesh.face_normals
    out = []
    for k in range(int(face_of.max()) + 1):
        idx = np.flatnonzero(face_of == k)
        if len(idx) == 0:
            continue
        w = area[idx] / max(area[idx].sum(), 1e-18)
        c = (C[idx] * w[:, None]).sum(0)
        on = idx[np.argmin(np.linalg.norm(C[idx] - c, axis=1))]
        z = (N[idx] * w[:, None]).sum(0)
        z = N[on] if np.linalg.norm(z) < 1e-9 else z / np.linalg.norm(z)
        x = np.cross([0.0, 0.0, 1.0] if abs(z[2]) < 0.9 else [1.0, 0.0, 0.0], z)
        x /= np.linalg.norm(x)
        T = np.eye(4)
        T[:3, :3] = np.column_stack([x, np.cross(z, x), z])
        T[:3, 3] = C[on]
        out.append((f"face {k}", T))
    return out
