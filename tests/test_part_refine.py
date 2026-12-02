"""Refine the part mesh and group tolerances (phase 14 task 10)."""

import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_refine_keeps_shape_and_selection(tmp_path):
    from doc.files import open_project
    from doc.part_refine import refine_part

    d = open_project(ROOT / "examples" / "rail_long_part")
    m0 = d.part_mesh()
    feats0 = d.get("features")
    part, feats = refine_part(d, 0.05, tmp_path)
    assert Path(part.mesh).is_file() and part.units == "m"
    d.set("part", part)
    d.set("features", feats)
    m1 = d.part_mesh()
    assert len(m1.faces) > len(m0.faces)
    assert abs(m1.area - m0.area) < 1e-6 * max(m0.area, 1)
    for name, f in feats0.items():
        if f.faces:
            a0 = m0.area_faces[f.faces].sum()
            assert m1.area_faces[feats[name].faces].sum() == pytest.approx(a0, rel=1e-6)
    with pytest.raises(ValueError):
        refine_part(d, 0.0, tmp_path)


def test_group_tolerances():
    from core.schema import TargetGroup
    from doc.part_refine import set_tolerances

    g = TargetGroup(name="a")
    g2 = set_tolerances(g, spin_deg=15, tilt_deg=10, standoff_mm=5, tcps=["tip"])
    assert (
        g2.spin_deg == 15
        and g2.tilt_deg == 10
        and g2.standoff_m == pytest.approx(0.005)
        and g2.tcps == ["tip"]
    )
    assert set_tolerances(g2, spin_deg=-1).spin_deg == "free"
    with pytest.raises(ValueError):
        set_tolerances(g, tilt_deg=120)


@pytest.mark.gui
def test_targets_panel_advanced(qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    proj = tmp_path / "p"
    shutil.copytree(ROOT / "examples" / "rail_long_part", proj)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        w.set_advanced(False)
        assert w.open_folder(proj)
        tp = w.targets
        assert tp.tol_box.isHidden() and tp.refine_box.isHidden()
        w.set_advanced(True)
        assert not tp.tol_box.isHidden()
        name = tp.current_group()
        n = w.undo_stack.count()
        assert tp.set_tolerances(tilt_deg=12.0)
        g = next(g for g in w.doc.get("targets").groups if g.name == name)
        assert g.tilt_deg == 12.0 and w.undo_stack.count() == n + 1
        faces0 = len(w.doc.part_mesh().faces)
        assert tp.refine_mesh(50.0)
        assert len(w.doc.part_mesh().faces) > faces0 and w.undo_stack.count() == n + 2
        w.undo_stack.undo()
        assert len(w.doc.part_mesh().faces) == faces0
    finally:
        w.set_advanced(False)
        w.undo_stack.setClean()
        w.close()
