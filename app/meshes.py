"""trimesh -> pyvista, and the scene colours (from the v1 Qt prototype)."""

from __future__ import annotations

import numpy as np
import pyvista as pv
import trimesh

ROBOT_COLOR, TOOL_COLOR, PART_COLOR, CARRIER_COLOR = "#c8ccd2", "#e2a33b", "#6f8fb8", "#7a7f87"
TARGET_COLOR, STAYOUT_COLOR = "#00b3a4", "#e5484d"
SELECT_COLOR, PATH_COLOR = "#f5d90a", "#f76b15"
COLLISION_COLOR = "#ff2a2a"  # robot links / tool / carriage in collision (path playback)


def to_pv(mesh: trimesh.Trimesh) -> pv.PolyData:
    faces = np.column_stack([np.full(len(mesh.faces), 3), mesh.faces]).ravel()
    return pv.PolyData(np.asarray(mesh.vertices, float), faces)


def load_visual(path: str, scale) -> trimesh.Trimesh | None:
    """A URDF visual mesh, scaled; None when it cannot be read (the link is then not drawn)."""
    try:
        m = trimesh.load(path, force="mesh")
    except Exception:  # noqa: BLE001 - a missing visual must not stop the window
        return None
    if not isinstance(m, trimesh.Trimesh) or len(m.faces) == 0:
        return None
    m.apply_transform(np.diag([*np.asarray(scale, float), 1.0]))
    return m
