"""Picking target points (GitHub #3): which targets are under a click, a lasso or a brush on the
screen (only those facing the camera, so a click never takes a point on the far side of the part),
a target's 6-DOF frame in the part coordinate system, and deleting picked targets as one undo step.

A deleted target of a generated group is also written into the group's ``removed`` list (like the
*Delete points* tool), so it stays deleted when the group is made again with other settings.
"""

from __future__ import annotations

import numpy as np

from core.transforms import matrix_to_rpy


def front_facing(P_world, N_world, cam_pos) -> np.ndarray:
    """True for targets whose outward normal points towards the camera."""
    P, N = np.asarray(P_world, float).reshape(-1, 3), np.asarray(N_world, float).reshape(-1, 3)
    return np.einsum("ij,ij->i", N, np.asarray(cam_pos, float) - P) > 0


def in_polygon(xy, poly) -> np.ndarray:
    """Even-odd test of display points ``xy`` (n x 2) against a closed loop ``poly`` (m x 2)."""
    xy, poly = np.asarray(xy, float).reshape(-1, 2), np.asarray(poly, float).reshape(-1, 2)
    inside = np.zeros(len(xy), bool)
    if len(poly) < 3:
        return inside
    x, y = xy[:, 0], xy[:, 1]
    for (x0, y0), (x1, y1) in zip(poly, np.roll(poly, -1, axis=0), strict=True):
        crosses = (y0 > y) != (y1 > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            xc = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
        inside ^= crosses & (x < xc)
    return inside


def within(xy, center, radius) -> np.ndarray:
    xy = np.asarray(xy, float).reshape(-1, 2)
    return np.linalg.norm(xy - np.asarray(center, float), axis=1) <= float(radius)


def nearest(xy, at, radius, mask) -> int | None:
    """Index of the masked display point closest to ``at`` within ``radius`` px, else None."""
    xy = np.asarray(xy, float).reshape(-1, 2)
    if not len(xy):
        return None
    d = np.linalg.norm(xy - np.asarray(at, float), axis=1)
    d[~np.asarray(mask, bool)] = np.inf
    i = int(np.argmin(d))
    return i if d[i] <= radius else None


def target_frame(p, n) -> np.ndarray:
    """4x4 frame of a target in the part frame: origin at the point, z the outward normal, x
    the part's x (or y when the normal is along x) made square to z."""
    z = np.asarray(n, float)
    z = z / np.linalg.norm(z)
    ref = np.array([1.0, 0, 0]) if abs(z[0]) < 0.9 else np.array([0, 1.0, 0])
    x = ref - z * (ref @ z)
    x /= np.linalg.norm(x)
    T = np.eye(4)
    T[:3, :3] = np.column_stack([x, np.cross(z, x), z])
    T[:3, 3] = np.asarray(p, float)
    return T


def point_info(doc, pid: int) -> dict:
    """Name, group, position (mm) and orientation (roll, pitch, yaw in degrees) of target ``pid``
    in the part frame, with its normal."""
    pt = next((q for q in doc.get("targets").points if q.id == int(pid)), None)
    if pt is None:
        raise KeyError(f"no target {pid}")
    T = target_frame(pt.p, pt.n)
    return {
        "name": f"P{pt.id}",
        "group": pt.group,
        "xyz_mm": np.asarray(pt.p, float) * 1000,
        "rpy_deg": np.degrees(matrix_to_rpy(T[:3, :3])),
        "normal": np.asarray(pt.n, float),
    }


def info_text(info: dict) -> str:
    x, y, z = info["xyz_mm"]
    r, p, w = info["rpy_deg"]
    nx, ny, nz = info["normal"]
    return (
        f"{info['name']} (group {info['group']}), part frame:\n"
        f"x {x:.2f}  y {y:.2f}  z {z:.2f} mm\n"
        f"rx {r:.2f}  ry {p:.2f}  rz {w:.2f} deg\n"
        f"normal ({nx:.4f}, {ny:.4f}, {nz:.4f})"
    )


def delete_ids(doc, ids) -> dict:
    """Items to set (one undo step) that delete targets ``ids``; {} when none of them exist."""
    ids = {int(i) for i in ids}
    t = doc.get("targets")
    gone = [p for p in t.points if p.id in ids]
    if not gone:
        return {}
    feats = dict(doc.get("features"))
    for name in {p.group for p in gone}:
        f = feats.get(name)
        if f is None:
            continue
        P = [np.asarray(p.p, float) for p in gone if p.group == name]
        tol = f.tol_mm / 1000
        added = [a for a in f.added if not any(np.linalg.norm(np.asarray(a[0]) - q) <= tol for q in P)]
        was_added = [q for q in P if any(np.linalg.norm(np.asarray(a[0]) - q) <= tol for a in f.added)]
        removed = list(f.removed) + [tuple(map(float, q)) for q in P if not any(q is w for w in was_added)]
        feats[name] = f.model_copy(update={"added": added, "removed": removed})
    new = t.model_copy(update={"points": [p for p in t.points if p.id not in ids]})
    return {"targets": new, "features": feats}
