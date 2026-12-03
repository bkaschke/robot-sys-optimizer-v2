"""Pass / dwell map (review round 2026-12-02): the part's faces painted as the tool's footprint
passes during playback (sander disc, scanner field of view, spray plume at the gun's stand-off);
at the end a heat map of pass count or dwell time. Visual only: the footprint is a doc item that is
not a plan input."""

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import trimesh

ROOT = Path(__file__).resolve().parents[1]


def test_footprint_item(tmp_path):
    from doc.extras import Footprint
    from doc.files import open_project, save_project

    d = open_project(ROOT / "examples" / "rail_long_part")
    fp = d.get("footprint")
    assert fp == Footprint() and fp.resolved(d.get("tool").process) in ("disc", "fov", "plume")
    assert Footprint(shape="plume").width_m() == pytest.approx(
        np.interp(0.2, [0.1, 0.2, 0.3], [0.08, 0.15, 0.22])
    )
    keys = [s.key for s in d.get("results")]
    before = {k: d.out_of_date(k) for k in keys}
    d.set("footprint", Footprint(shape="fov", fov_w_m=0.3, fov_d_m=0.1))
    assert {k: d.out_of_date(k) for k in keys} == before  # visual only
    save_project(d, tmp_path / "p")
    assert open_project(tmp_path / "p").get("footprint").fov_w_m == pytest.approx(0.3)
    with pytest.raises(ValueError):
        Footprint(plume=[(0.2, -0.1)])


def _plate_and_pass():
    """A 1 x 0.2 m plate (z up, normal +z) and the tool passing along x at y = 0, then back."""
    plate = trimesh.creation.box((1.0, 0.2, 0.01))
    plate.apply_translation((0.5, 0.0, -0.005))
    v, f = trimesh.remesh.subdivide_to_size(plate.vertices, plate.faces, max_edge=0.01)
    plate = trimesh.Trimesh(v, f)
    S = []
    R = np.diag([1.0, -1.0, -1.0])  # tool z into the part (-z)
    for x in [*np.linspace(0.1, 0.9, 41), *np.linspace(0.9, 0.1, 41)]:
        T = np.eye(4)
        T[:3, :3], T[:3, 3] = R, (x, 0.0, 0.0)
        S.append(
            SimpleNamespace(T_part_tcp=T, q=np.zeros(6), kind="", station=0, carrier=None, a=1, b=2, s=0.0)
        )
    times = list(np.arange(len(S)) * 0.2)
    return plate, S, times


def test_passes_and_dwell():
    from doc.extras import Footprint
    from doc.process_map import ProcessMap

    plate, S, times = _plate_and_pass()
    pm = ProcessMap(plate, S, times, Footprint(shape="disc", disc_d_m=0.1), "sanding")
    passes, dwell = pm.upto(len(S) - 1)
    c = plate.triangles_center
    mid = (np.abs(c[:, 0] - 0.5) < 0.05) & (np.abs(c[:, 1]) < 0.02) & (c[:, 2] > -0.001)
    far = (np.abs(c[:, 1]) > 0.08) & (c[:, 2] > -0.001)
    assert mid.any() and np.all(passes[mid] == 2) and np.all(dwell[mid] > 0)
    assert np.all(passes[far] == 0) and np.all(dwell[far] == 0)
    bottom = c[:, 2] < -0.009
    assert np.all(passes[bottom] == 0)  # faces turned away from the tool are not painted
    p_half, d_half = pm.upto(40)  # the way out only
    assert np.all(p_half[mid] == 1) and np.all(d_half <= dwell + 1e-12)
    rgb = pm.colors(passes, "passes")
    assert rgb.shape == (len(plate.faces), 3) and rgb.dtype == np.uint8


def test_fov_is_a_rectangle():
    from doc.extras import Footprint
    from doc.process_map import ProcessMap

    plate, S, times = _plate_and_pass()
    pm = ProcessMap(plate, S[:2], times[:2], Footprint(shape="fov", fov_w_m=0.16, fov_d_m=0.04), "scanning")
    hit = pm.covered(0)
    c = plate.triangles_center[hit]
    T = S[0].T_part_tcp
    local = (c - T[:3, 3]) @ T[:3, :3]
    assert (
        len(c) and np.all(np.abs(local[:, 0]) <= 0.08 + 1e-9) and np.all(np.abs(local[:, 1]) <= 0.02 + 1e-9)
    )


def test_upto_forward_matches_from_scratch():
    from doc.extras import Footprint
    from doc.process_map import ProcessMap

    plate, S, times = _plate_and_pass()
    pm = ProcessMap(plate, S, times, Footprint(shape="disc", disc_d_m=0.1), "sanding")
    for i in (5, 20, 60, 81):  # played forward tick by tick
        p_inc, d_inc = pm.upto(i)
    fresh = ProcessMap(plate, S, times, Footprint(shape="disc", disc_d_m=0.1), "sanding")
    p_all, d_all = fresh.upto(81)
    assert np.array_equal(p_inc, p_all) and np.allclose(d_inc, d_all)
