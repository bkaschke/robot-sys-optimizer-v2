"""A robot from a URDF (phase 14; v1 Robot & cell ▸ Upload URDF): a folder or .zip with the URDF
and its meshes is copied into the project's ``assets/robots/<name>/`` and becomes the project's
robot. It uses the numeric IK: display, jogging and the reach check work; the planners need an
analytic solver (a built-in robot) and say so."""

from __future__ import annotations

import re
from pathlib import Path

from core.schema import Pose, Robot


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "robot"


def import_robot(src: Path, root: Path, base_pose: Pose | None = None) -> Robot:
    """Copy ``src`` (a URDF folder, a .urdf file in one, or a .zip) under ``root/assets/robots``;
    the robot item pointing at it (flange = the end of the longest chain). Raises ValueError."""
    from core.urdf_import import URDFImportError, import_urdf, import_urdf_zip

    src = Path(src)
    if not src.exists():
        raise ValueError(f"not found: {src}")
    folder = src.parent if src.is_file() and src.suffix.lower() == ".urdf" else src
    dest = Path(root) / "assets" / "robots" / _safe(src.stem)
    try:
        if src.suffix.lower() == ".zip":
            info = import_urdf_zip(src.read_bytes(), dest)
        else:
            info = import_urdf(folder, dest)
    except (URDFImportError, OSError) as e:
        raise ValueError(f"URDF import failed: {e}") from e
    return Robot(
        name=None,
        urdf=str(info.path.resolve()),
        flange_link=info.leaf_link,
        ik="numeric",
        base_pose=base_pose or Pose(),
    )
