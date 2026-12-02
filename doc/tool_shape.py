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
    "pose": "Head pose (x, y, z, rx, ry, rz)",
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


def set_radius(ee: EndEffector, radius_m: float) -> EndEffector:
    if radius_m <= 0:
        raise ValueError("the tube radius must be above 0")
    return _with_ext(ee, radius=float(radius_m))
