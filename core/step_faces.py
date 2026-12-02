"""STEP parts as B-rep faces (v2 design 6.5).

A mesh (STL) only has triangles: selecting a CAD surface means brushing or flood-filling by normal.
A STEP file has the real faces. ``load_step`` tessellates each B-rep face and keeps, per triangle, the
index of the face it came from (``face_of``), so one click selects a whole CAD face, cleanly up to
its edges. OpenCascade reads the file in millimetres; the mesh is returned in metres.

Triangles of reversed faces are flipped (as CadQuery's own ``tessellate``), so normals point out of
the solid. Vertices are merged across face seams, keeping triangle order, so brushes, fills and the
grid's edge inset see one connected surface where faces meet.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import trimesh

STEP_EXTS = (".step", ".stp")


@dataclass
class StepMesh:
    mesh: trimesh.Trimesh  # metres
    face_of: np.ndarray  # B-rep face index per triangle
    n_faces: int


def load_step(path: Path, tolerance_mm: float = 0.5, angular: float = 0.2) -> StepMesh:
    import cadquery as cq
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_Orientation
    from OCP.TopLoc import TopLoc_Location

    path = Path(path)
    try:
        shape = cq.importers.importStep(str(path)).val()
    except Exception as e:  # noqa: BLE001 - OCC raises plain exceptions for unreadable files
        raise ValueError(f"{path.name} cannot be read as STEP: {e}") from e
    faces = shape.Faces()
    if not faces:
        raise ValueError(f"{path.name} has no faces")
    shape.mesh(tolerance_mm, angular)
    V, T, F = [], [], []
    offset = 0
    for k, f in enumerate(faces):
        loc = TopLoc_Location()
        poly = BRep_Tool.Triangulation_s(f.wrapped, loc)
        if poly is None:
            continue
        trsf = loc.Transformation()
        n = poly.NbNodes()
        pts = [poly.Node(i).Transformed(trsf) for i in range(1, n + 1)]
        V.append(np.array([(p.X(), p.Y(), p.Z()) for p in pts], float))
        tri = np.array([(t.Value(1), t.Value(2), t.Value(3)) for t in poly.Triangles()], int) - 1 + offset
        if f.wrapped.Orientation() == TopAbs_Orientation.TopAbs_REVERSED:
            tri = tri[:, [0, 2, 1]]
        T.append(tri)
        F.append(np.full(len(tri), k, int))
        offset += n
    if not T:
        raise ValueError(f"{path.name}: no face could be tessellated")
    mesh = trimesh.Trimesh(np.vstack(V) * 1e-3, np.vstack(T), process=False)
    mesh.merge_vertices()  # keeps the triangle order (face_of stays valid)
    return StepMesh(mesh, np.concatenate(F), len(faces))
