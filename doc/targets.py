"""Target groups as features (v2 design 6.2: "generators are kept, not just their output").

A ``GroupFeature`` is what made a group's points: the selected triangles of the part, the method and
its settings, plus hand edits (points added; generated points deleted). Changing a setting runs the
generator again (``regenerate``) like a CAD feature; the hand edits are applied on top. Points keep
their ids where nothing changed for them (other groups); new points get ids never used before, so a
plan's point ids never point at a different point.

A group without a feature is *frozen*: its points are kept as they are (v1 projects, imported CSV).
"""

from __future__ import annotations

import numpy as np
import trimesh
from pydantic import BaseModel, ConfigDict, Field

from core import targets as tg
from core.schema import TargetGroup, TargetPoint, Targets
from core.surface_grid import surface_grid

METHODS = ("grid", "projected", "poisson", "raster")
LABELS = {
    "grid": "Surface grid (rows / columns)",
    "projected": "Projected grid",
    "poisson": "Even spacing",
    "raster": "Raster lines",
}
# the fields each method uses (the panel shows only these)
METHOD_FIELDS = {
    "grid": ("row_mm", "col_mm", "inset_mm", "angle_deg"),
    "projected": ("spacing_mm",),
    "poisson": ("spacing_mm",),
    "raster": ("stepover_mm", "spacing_mm"),
}
Vec3 = tuple[float, float, float]


class GroupFeature(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    faces: list[int] = Field(default_factory=list)  # triangles of the part mesh
    brep_faces: list[int] = Field(default_factory=list)  # STEP faces picked (for the user's eyes)
    method: str = "grid"
    row_mm: float = Field(default=50.0, gt=0)
    col_mm: float = Field(default=50.0, gt=0)
    spacing_mm: float = Field(default=50.0, gt=0)
    stepover_mm: float = Field(default=50.0, gt=0)
    inset_mm: float = Field(default=0.0, ge=0)
    angle_deg: float = 0.0
    added: list[tuple[Vec3, Vec3]] = Field(default_factory=list)  # (p, n), part frame
    removed: list[Vec3] = Field(default_factory=list)  # positions of deleted generated points
    tol_mm: float = Field(default=2.0, gt=0)


def generate(mesh: trimesh.Trimesh, f: GroupFeature) -> tuple[np.ndarray, np.ndarray, str]:
    """Points and normals (part frame) of the feature's generator, and a note for the user."""
    faces = np.asarray(f.faces, int)
    if len(faces) == 0:
        raise ValueError("Select a surface of the part first (click a face, brush or fill).")
    if faces.min() < 0 or faces.max() >= len(mesh.faces):
        raise ValueError("The selection does not fit this part (was the part changed?). Select again.")
    note = ""
    if f.method == "grid":
        P, N, info = surface_grid(
            mesh, faces, f.row_mm / 1000, f.col_mm / 1000, f.inset_mm / 1000, f.angle_deg
        )
        note = f"{info.rows} rows on {info.area_m2:.2f} m²"
        if info.dropped_at_edge:
            note += f", {info.dropped_at_edge} within the edge inset left out"
        note += "".join(f". {w}" for w in info.warnings)
    elif f.method == "projected":
        P, N = tg.projected_grid(mesh, faces, f.spacing_mm / 1000)
    elif f.method == "poisson":
        P, N = tg.poisson_disk(mesh, faces, f.spacing_mm / 1000)
    elif f.method == "raster":
        P, N = tg.raster(mesh, faces, f.stepover_mm / 1000, f.spacing_mm / 1000)
    else:
        raise ValueError(f"unknown method {f.method!r}")
    P, N = np.asarray(P, float).reshape(-1, 3), np.asarray(N, float).reshape(-1, 3)
    if len(P) == 0:
        raise ValueError("No points fit on the selection: make the spacing smaller or select more surface.")
    return P, N, note


def apply_edits(P: np.ndarray, N: np.ndarray, f: GroupFeature) -> tuple[np.ndarray, np.ndarray]:
    """Generated points minus the deleted ones (within ``tol_mm``), plus the added ones."""
    keep = np.ones(len(P), bool)
    tol = f.tol_mm / 1000
    for r in f.removed:
        keep &= np.linalg.norm(P - np.asarray(r, float), axis=1) > tol
    P, N = P[keep], N[keep]
    if f.added:
        A = np.array([a[0] for a in f.added], float)
        B = np.array([a[1] for a in f.added], float)
        P, N = np.vstack([P, A]), np.vstack([N, B])
    return P, N


def rebuild_group(targets: Targets, name: str, P: np.ndarray, N: np.ndarray) -> Targets:
    """``targets`` with group ``name``'s points replaced by P, N (group added if new). Other points
    keep their ids; new ids start after the largest id in use."""
    groups = list(targets.groups)
    if name not in {g.name for g in groups}:
        groups.append(TargetGroup(name=name))
    others = [p for p in targets.points if p.group != name]
    start = max((p.id for p in targets.points), default=-1) + 1
    new = [
        TargetPoint(id=start + i, p=tuple(map(float, p)), n=tuple(map(float, n)), group=name)
        for i, (p, n) in enumerate(zip(P, N, strict=True))
    ]
    return Targets(groups=groups, points=others + new)


def regenerate(doc, name: str, feature: GroupFeature) -> tuple[Targets, dict[str, GroupFeature]]:
    """New (targets, features) with group ``name`` made by ``feature``; apply with ``SetItems``."""
    P, N, _note = generate(doc.part_mesh(), feature)
    P, N = apply_edits(P, N, feature)
    features = dict(doc.get("features"))
    features[name] = feature
    return rebuild_group(doc.get("targets"), name, P, N), features


def delete_group(doc, name: str) -> tuple[Targets, dict[str, GroupFeature]]:
    t = doc.get("targets")
    targets = Targets(
        groups=[g for g in t.groups if g.name != name], points=[p for p in t.points if p.group != name]
    )
    features = {k: v for k, v in doc.get("features").items() if k != name}
    return targets, features
