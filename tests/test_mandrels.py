"""Aerospace layup mandrels (design section 10): generated STEP (mm) + STL (m) test parts."""

from pathlib import Path

import numpy as np
import pytest

from core import mandrels

# (x range, y range) of the bounding box in mm: length along x, width along y
BOUNDS = {
    "wing_skin": ((7500, 8500), (2300, 2800)),
    "fuselage_panel": ((5500, 6500), None),
    "spar": ((9500, 10500), None),
    "nacelle": ((2700, 3300), (2300, 2700)),
}


@pytest.fixture(scope="module")
def exported(tmp_path_factory) -> dict[str, Path]:
    out = tmp_path_factory.mktemp("mandrels")
    files = mandrels.export_all(out)
    return {p.name: p for p in files}


@pytest.mark.parametrize("name", sorted(BOUNDS))
def test_bounds(name):
    bb = mandrels.BUILDERS[name]().val().BoundingBox()
    (x0, x1), yr = BOUNDS[name]
    assert x0 <= bb.xlen <= x1, bb.xlen
    if yr is not None:
        assert yr[0] <= bb.ylen <= yr[1], bb.ylen
    assert abs(bb.zmin) <= 1.0


@pytest.mark.parametrize("name", sorted(BOUNDS))
def test_step_has_faces(exported, name):
    import cadquery as cq

    shape = cq.importers.importStep(str(exported[f"{name}.step"])).val()
    assert shape.isValid()
    assert len(shape.Faces()) >= 6


@pytest.mark.parametrize("name", sorted(BOUNDS))
def test_stl_units(exported, name):
    import trimesh

    from core.mesh_units import guess_units

    m = trimesh.load(exported[f"{name}.stl"], force="mesh")
    extent = float(max(m.extents))
    assert extent < 11.0  # metres
    assert guess_units(extent)[0] == "m"


def test_targets_on_top(exported):
    import trimesh

    from core.surface_grid import surface_grid

    m = trimesh.load(exported["wing_skin.stl"], force="mesh")
    faces = np.flatnonzero(m.face_normals[:, 2] > 0.7)
    P, N, _info = surface_grid(m, faces, 0.2, 0.2)
    assert len(P) > 100
    assert np.all(N[:, 2] > 0.5)
