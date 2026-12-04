"""Part units and scale (GitHub #1): how many metres one unit of the part's file is.

A mesh file (STL / OBJ / PLY) has no units: the user says mm, m or in, and may add a custom scale
on top (a model drawn at 1:2, say). A STEP file carries its own units, which the reader already
applies, so only the scale counts there. ``rescaled`` changes them as one undo step that also
scales the target points (and a group's hand-placed / deleted points) about the part origin, so
the points stay on the surface; plans are cleared by ``doc.commands`` (GitHub #6).
"""

from __future__ import annotations

import numpy as np

from doc.document import STEP_EXTS, UNIT_SCALE

UNITS = ("mm", "m", "in")


def is_step(doc) -> bool:
    part = doc.get("part")
    return part is not None and doc.resolve(part.mesh).suffix.lower() in STEP_EXTS


def factor(part, step: bool) -> float:
    """Metres per file unit (STEP: the scale only; its units are applied by the reader)."""
    return float(part.scale) if step else UNIT_SCALE[part.units] * float(part.scale)


def raw_extents(doc) -> np.ndarray:
    """The part's size in its file's units (STEP: metres as read)."""
    part = doc.get("part")
    return doc.part_mesh().extents / factor(part, is_step(doc))


def sizes(doc) -> dict[str, np.ndarray]:
    """Size in metres for each units choice (scale 1), to show beside the choice."""
    raw = raw_extents(doc)
    if is_step(doc):
        return {"mm": raw.copy()}
    return {u: raw * UNIT_SCALE[u] for u in UNITS}


def size_text(ext_m) -> str:
    """'2.40 m × 0.90 m × 0.10 m', or in mm below 1 m."""
    ex = np.asarray(ext_m, float)
    if ex.max() >= 1.0:
        return " × ".join(f"{v:.2f} m" for v in ex)
    return " × ".join(f"{v * 1000:.0f} mm" for v in ex)


def rescaled(doc, units: str, scale: float) -> dict:
    """Items to set (one undo step) for the new units / scale; {} when nothing changes."""
    part = doc.get("part")
    if part is None:
        raise ValueError("no part loaded")
    if units not in UNITS:
        raise ValueError(f"units must be one of {', '.join(UNITS)}")
    if not scale > 0:
        raise ValueError("the scale must be above 0")
    step = is_step(doc)
    if step:
        units = part.units
    new = part.model_copy(update={"units": units, "scale": float(scale)})
    if new == part:
        return {}
    k = factor(new, step) / factor(part, step)
    t = doc.get("targets")
    pts = [p.model_copy(update={"p": tuple(float(v) * k for v in p.p)}) for p in t.points]
    feats = {}
    for name, f in doc.get("features").items():
        feats[name] = f.model_copy(
            update={
                "added": [(tuple(float(v) * k for v in p), n) for p, n in f.added],
                "removed": [tuple(float(v) * k for v in p) for p in f.removed],
            }
        )
    return {"part": new, "targets": t.model_copy(update={"points": pts}), "features": feats}
