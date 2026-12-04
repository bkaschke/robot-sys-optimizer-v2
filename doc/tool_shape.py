"""The tool's parametric shape (phase 14; v1 Tool tab ▸ Extension): the connector between the
flange mount and the tool head. Each value has a range the tool optimizer may use (min = max fixes
it) and a nominal (the shape drawn and planned with until a design is chosen). Pure functions on
``EndEffector``: each returns a new, validated one."""

from __future__ import annotations

import numpy as np

from core.schema import BENT2_KEYS, LEGACY_KEYS, POSE_KEYS, EndEffector

TYPES = ("straight", "bent", "bent2", "pose")
TYPE_LABELS = {
    "straight": "Straight (length)",
    "bent": "Bent (length, bend, offset, roll)",
    "bent2": "Two bends",
    "pose": "Free spline (head x, y, z, rx, ry, rz)",
}
# key: (label, GUI units per SI unit)
FIELDS = {
    "L": ("Length", 1000.0),
    "theta_deg": ("Bend", 1.0),
    "d": ("Offset", 1000.0),
    "roll_deg": ("Roll", 1.0),
    "theta2_deg": ("Bend 2", 1.0),
    "d2": ("Offset 2", 1000.0),
    "x": ("x", 1000.0),
    "y": ("y", 1000.0),
    "z": ("z", 1000.0),
    "rx_deg": ("rx", 1.0),
    "ry_deg": ("ry", 1.0),
    "rz_deg": ("rz", 1.0),
}


def unit(key: str) -> str:
    return "mm" if FIELDS[key][1] == 1000.0 else "°"


def keys_for(kind: str) -> tuple[str, ...]:
    if kind == "pose":
        return POSE_KEYS
    if kind == "bent2":
        return BENT2_KEYS
    if kind == "straight":
        return ("L", "roll_deg")
    return LEGACY_KEYS


def free_keys(ee: EndEffector) -> list[str]:
    """Values the optimizer may change (range wider than a point)."""
    x = ee.extension
    return [k for k in keys_for(x.type) if getattr(x, k)[1] - getattr(x, k)[0] > 1e-9]


def _with_ext(ee: EndEffector, **upd) -> EndEffector:
    x = ee.extension.model_copy(update=upd)
    n = x.nominal.model_copy(
        update={k: float(np.clip(getattr(x.nominal, k), *getattr(x, k))) for k in keys_for(x.type)}
    )
    data = ee.model_dump()
    data["extension"] = {**x.model_dump(), "nominal": n.model_dump()}
    return EndEffector.model_validate(data)


def set_type(ee: EndEffector, kind: str) -> EndEffector:
    if kind not in TYPES:
        raise ValueError(f"unknown tool shape {kind!r}")
    upd: dict = {"type": kind}
    if kind not in ("bent", "bent2"):
        upd.update(theta_deg=(0.0, 0.0), d=(0.0, 0.0))
    if kind != "bent2":
        upd.update(theta2_deg=(0.0, 0.0), d2=(0.0, 0.0))
    return _with_ext(ee, **upd)


def set_range(ee: EndEffector, key: str, lo: float, hi: float) -> EndEffector:
    """Range of ``key`` in SI units (m / deg); min > max is refused."""
    if key not in keys_for(ee.extension.type):
        raise ValueError(f"{FIELDS[key][0]} is not part of a {ee.extension.type} tool")
    lo, hi = float(lo), float(hi)
    if lo > hi:
        raise ValueError(f"{FIELDS[key][0]}: the minimum is above the maximum")
    if key in ("L", "z") and lo < 0:
        raise ValueError(f"{FIELDS[key][0]} cannot be negative")
    return _with_ext(ee, **{key: (lo, hi)})


def set_nominal(ee: EndEffector, key: str, value: float) -> EndEffector:
    lo, hi = getattr(ee.extension, key)
    v = float(np.clip(float(value), lo, hi))
    x = ee.extension
    return _with_ext(ee, nominal=x.nominal.model_copy(update={key: v}))


def set_collision(ee: EndEffector, on: bool) -> EndEffector:
    """Whether the connector tube counts in collision checks (GitHub #8)."""
    return _with_ext(ee, collision=bool(on))


# handle drags (GitHub #8): (kind, axis of the mount frame) -> value; amounts in m / rad
DRAG_KEYS = {
    "pose": {
        ("move", 0): "x",
        ("move", 1): "y",
        ("move", 2): "z",
        ("turn", 0): "rx_deg",
        ("turn", 1): "ry_deg",
        ("turn", 2): "rz_deg",
    },
    "bent": {("move", 2): "L", ("move", 1): "d", ("turn", 0): "theta_deg", ("turn", 2): "roll_deg"},
    "bent2": {("move", 2): "L", ("move", 1): "d", ("turn", 0): "theta_deg", ("turn", 2): "roll_deg"},
    "straight": {("move", 2): "L", ("turn", 2): "roll_deg"},
}


def drag_key(ee: EndEffector, kind: str, axis: int) -> str | None:
    """The value a handle drag changes, or None when the arrow / ring is not part of this tool
    or its range is fixed."""
    k = DRAG_KEYS.get(ee.extension.type, {}).get((kind, int(axis)))
    if k is None:
        return None
    lo, hi = getattr(ee.extension, k)
    return k if hi - lo > 1e-12 else None


def drag_value(ee: EndEffector, kind: str, axis: int, amount: float) -> EndEffector:
    """``ee`` with the nominal moved by a handle drag of ``amount`` (m along / rad about a mount
    axis), kept inside its range; unchanged when the drag does not apply."""
    k = drag_key(ee, kind, axis)
    if k is None:
        return ee
    v = getattr(ee.extension.nominal, k) + (np.degrees(amount) if k.endswith("_deg") else float(amount))
    return set_nominal(ee, k, v)


def set_radius(ee: EndEffector, radius_m: float) -> EndEffector:
    if radius_m <= 0:
        raise ValueError("the tube radius must be above 0")
    return _with_ext(ee, radius=float(radius_m))
