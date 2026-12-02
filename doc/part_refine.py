"""Refine the part mesh (phase 14; v1 Targets ▸ Refine part mesh) and edit a target group's
tolerances (v1 Targets ▸ Groups & tolerances).

Refining splits the part's triangles until no edge is longer than ``max_edge``. The shape does not
change; picking, region growing, brushes and normals work on the finer mesh (coarse CAD exports
with long thin triangles). The result is saved as ``assets/parts/<name>_refined_<N>mm.stl`` (metres)
and becomes the part; each group's selected triangles follow to their pieces and the points stay.
A STEP part loses its B-rep faces (the STL has none)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh

from core.schema import Part, TargetGroup


def refine_part(doc, max_edge_m: float, root: Path) -> tuple[Part, dict]:
    """(part item for the refined mesh, features with remapped faces). Raises ValueError."""
    if doc.project.part is None:
        raise ValueError("Import a part first.")
    if max_edge_m <= 0:
        raise ValueError("The edge length must be above 0.")
    m = doc.part_mesh()
    V, F, idx = trimesh.remesh.subdivide_to_size(
        m.vertices, m.faces, float(max_edge_m), max_iter=12, return_index=True
    )
    if len(F) > 2_000_000:
        raise ValueError(f"{len(F):,} triangles is too many; use a longer edge.")
    stem = Path(doc.project.part.mesh).stem.split("_refined_")[0]
    dest = Path(root) / "assets" / "parts" / f"{stem}_refined_{max_edge_m * 1000:.0f}mm.stl"
    dest.parent.mkdir(parents=True, exist_ok=True)
    trimesh.Trimesh(V, F, process=False).export(dest)
    idx = np.asarray(idx)
    feats = {}
    for name, f in doc.get("features").items():
        keep = np.flatnonzero(np.isin(idx, np.asarray(f.faces, int)))
        feats[name] = f.model_copy(update={"faces": [int(i) for i in keep]})
    part = doc.project.part.model_copy(
        update={"mesh": str(dest.resolve()), "units": "m", "collision_mesh": None}
    )
    return part, feats


def set_tolerances(
    group: TargetGroup,
    spin_deg: float | None = None,
    tilt_deg: float | None = None,
    standoff_mm: float | None = None,
    tcps: list[str] | None = None,
) -> TargetGroup:
    """``group`` with new tolerances. ``spin_deg``: ± half-width about the tool axis, None keeps,
    a negative value or 180 or more = free spin."""
    upd: dict = {}
    if spin_deg is not None:
        upd["spin_deg"] = "free" if spin_deg < 0 or spin_deg >= 180 else float(spin_deg)
    if tilt_deg is not None:
        upd["tilt_deg"] = float(tilt_deg)
    if standoff_mm is not None:
        upd["standoff_m"] = float(standoff_mm) / 1000
    if tcps is not None:
        upd["tcps"] = list(tcps)
    return TargetGroup.model_validate({**group.model_dump(), **upd})


def with_group(targets, group: TargetGroup):
    """``targets`` with ``group`` replacing the group of the same name (added when new)."""
    groups = [group if g.name == group.name else g for g in targets.groups]
    if all(g.name != group.name for g in targets.groups):
        groups.append(group)
    return targets.model_copy(update={"groups": groups})
