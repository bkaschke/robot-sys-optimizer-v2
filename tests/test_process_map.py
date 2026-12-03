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


@pytest.mark.gui
def test_paths_panel_paints_and_draws_the_footprint(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow
    from app.process_map_box import FootprintDialog

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        w.plan.preset.setCurrentIndex(w.plan.preset.findData("quick"))
        assert w.plan.run(block=True) and w.paths.build(block=True)
        p, box, v = w.paths, w.paths.process_map, w.view
        n = len(p.out.plan.samples)
        box.on.setChecked(True)
        p.go_to(n - 1)
        end = v._cov_pd.cell_data["rgb"].copy()
        grey = np.all(end == (158, 163, 173), axis=1)
        assert (~grey).sum() > 1000  # the end: the stripes the tool swept are painted
        p.go_to(n // 4)
        part = v._cov_pd.cell_data["rgb"]
        assert np.all(part == (158, 163, 173), axis=1).sum() > grey.sum()  # less painted earlier
        from app.legend import entries

        assert any("pass" in txt for _c, txt in entries(w))  # the colour key follows the map
        box.kind.setCurrentIndex(1)  # dwell
        assert any(txt.endswith(" s") for _c, txt in entries(w))
        assert v._cov_pd is not None
        box.on.setChecked(False)
        assert v._cov_pd is None or v._cov_src is None  # back to the plan's view of the part

        box.show_fp.setChecked(True)
        assert v.footprint_actor is not None and v.footprint_actor.GetVisibility()
        b0 = v.footprint_actor.GetBounds()
        dlg = FootprintDialog(w)
        dlg.shape.setCurrentIndex(dlg.shape.findData("disc"))
        dlg.disc.setValue(400)
        dlg.accept()
        assert w.doc.get("footprint").disc_d_m == pytest.approx(0.4)
        b1 = v.footprint_actor.GetBounds()
        assert max(b1[1] - b1[0], b1[3] - b1[2], b1[5] - b1[4]) > max(
            b0[1] - b0[0], b0[3] - b0[2], b0[5] - b0[4]
        )
        w.undo_stack.undo()
        assert w.doc.get("footprint").shape == "auto"
    finally:
        w.undo_stack.setClean()
        w.close()
