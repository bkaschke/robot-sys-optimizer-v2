"""Stay-out and reduced-speed zones (GitHub #16): name, shape (box or cylinder) and sizes, typed or
dragged by a face. Pure functions on ``schema.Primitive``: each returns a new, validated one.

A zone's frame is the middle of its bottom face (``core.carrier.primitive_mesh``). Sizes in metres:
a box has length (local x), width (local y) and height; a cylinder a diameter and a height. A face
drag moves that face only: the opposite face stays where it was (a box's centre shifts by half the
change); a cylinder's side handle changes the radius around its axis; the top moves up or down.
"""

from __future__ import annotations

import numpy as np

from core.schema import Pose, Primitive
from core.transforms import pose_to_matrix

SHAPES = ("box", "cylinder")
SHAPE_LABELS = {"box": "Box", "cylinder": "Cylinder"}
MIN_M = 0.01  # no size below 10 mm
SIZE_LABELS = {"length": "Length", "width": "Width", "diameter": "Diameter", "height": "Height"}
KEYS = {"box": ("length", "width", "height"), "cylinder": ("diameter", "height")}


def sizes(p: Primitive) -> dict[str, float]:
    if p.shape == "box":
        L, W, H = p.size
        return {"length": float(L), "width": float(W), "height": float(H)}
    if p.shape == "cylinder":
        return {"diameter": 2 * float(p.radius), "height": float(p.height)}
    return {}


def _with(p: Primitive, **upd) -> Primitive:
    data = p.model_dump()
    data.update(upd)
    return Primitive.model_validate(data)


def set_shape(p: Primitive, shape: str) -> Primitive:
    """Box <-> cylinder keeping the footprint's size (diameter = the longer side) and the height."""
    if shape not in SHAPES:
        raise ValueError(f"a zone is a box or a cylinder, not {shape!r}")
    if shape == p.shape:
        return p
    s = sizes(p)
    if shape == "cylinder":
        d = max(s.get("length", 1.0), s.get("width", 1.0))
        return _with(p, shape="cylinder", size=None, radius=d / 2, height=s.get("height", 1.0))
    d = s.get("diameter", 1.0)
    return _with(p, shape="box", size=(d, d, s.get("height", 1.0)), radius=None, height=None)


def set_size(p: Primitive, key: str, value_m: float) -> Primitive:
    if key not in KEYS.get(p.shape, ()):
        raise ValueError(f"a {p.shape} zone has no {key}")
    v = float(value_m)
    if v < MIN_M - 1e-12:
        raise ValueError(f"{SIZE_LABELS[key]} must be at least {MIN_M * 1000:.0f} mm")
    if p.shape == "box":
        L, W, H = p.size
        new = {"length": (v, W, H), "width": (L, v, H), "height": (L, W, v)}[key]
        return _with(p, size=tuple(float(x) for x in new))
    return _with(p, radius=v / 2) if key == "diameter" else _with(p, height=v)


def set_name(p: Primitive, name: str) -> Primitive:
    return _with(p, name=name.strip()[:64])


def face_handles(p: Primitive) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """(face, world point, world outward direction) of each size handle."""
    T = pose_to_matrix(p.pose)
    R, o = T[:3, :3], T[:3, 3]
    s = sizes(p)
    if p.shape == "box":
        L, W, H = s["length"], s["width"], s["height"]
        local = [("+x", (L / 2, 0, H / 2), 0, 1), ("-x", (-L / 2, 0, H / 2), 0, -1),
                 ("+y", (0, W / 2, H / 2), 1, 1), ("-y", (0, -W / 2, H / 2), 1, -1),
                 ("+z", (0, 0, H), 2, 1)]  # fmt: skip
    elif p.shape == "cylinder":
        r, H = s["diameter"] / 2, s["height"]
        local = [("r", (r, 0, H / 2), 0, 1), ("+z", (0, 0, H), 2, 1)]
    else:
        return []
    return [(f, o + R @ np.asarray(q, float), R[:, ax] * sign) for f, q, ax, sign in local]


def drag_face(p: Primitive, face: str, amount_m: float) -> Primitive:
    """``p`` with ``face`` moved ``amount_m`` outwards (negative: inwards), never below 10 mm."""
    s = sizes(p)
    a = float(amount_m)
    if face == "+z":
        return set_size(p, "height", max(MIN_M, s["height"] + a))
    if p.shape == "cylinder" and face == "r":
        return set_size(p, "diameter", max(MIN_M, s["diameter"] + 2 * a))
    if p.shape != "box" or face not in ("+x", "-x", "+y", "-y"):
        raise ValueError(f"a {p.shape} zone has no {face} handle")
    key, ax = ("length", 0) if face[1] == "x" else ("width", 1)
    sign = 1.0 if face[0] == "+" else -1.0
    new = max(MIN_M, s[key] + a)
    R = pose_to_matrix(p.pose)[:3, :3]
    xyz = np.asarray(p.pose.xyz, float) + R[:, ax] * sign * (new - s[key]) / 2
    q = set_size(p, key, new)
    return _with(q, pose=q.pose.model_copy(update={"xyz": tuple(float(v) for v in xyz)}).model_dump())


def new_zone(existing: list, shape: str = "box", speed_pct: float | None = None) -> Primitive:
    """A new stay-out (or, with ``speed_pct``, reduced-speed) zone placed beside the earlier ones."""
    speed = speed_pct is not None
    k = sum(1 for z in existing if (z.speed_pct is not None) == speed)
    name = f"{'speed zone' if speed else 'stay-out'} {k + 1}"
    pose = Pose(xyz=(-1.5, 1.5 + 1.2 * k, 0.0)) if speed else Pose(xyz=(1.5, 1.5 + 0.7 * k, 0.0))
    if shape == "cylinder":
        dims = {"radius": 0.5 if speed else 0.25, "height": 2.0 if speed else 1.0}
    else:
        dims = {"size": (1.0, 1.0, 2.0) if speed else (0.5, 0.5, 1.0)}
    return Primitive(name=name, shape=shape, attach="fixed", pose=pose, speed_pct=speed_pct, **dims)
