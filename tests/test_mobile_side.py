"""GitHub #5: a mobile base's side facing the part, the part sides it may work from and a standoff
range, set in Setup; the allowed band is drawn on the floor; the planner then works on the contour."""

from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _mobile_doc():
    from doc.files import open_project

    return open_project(ROOT / "examples" / "mobile_lift")


def test_set_contour_and_band():
    from doc.mobile_side import band_quads, contour_of, set_contour

    doc = _mobile_doc()
    b = set_contour(doc.get("axis"), ["front", "left"], ["+x", "-y"], 0.3, 0.6)
    assert b.robot_sides() == ["front", "left"] and b.part_sides == ["+x", "-y"]
    assert b.fixed_standoff_m == 0.3 and b.max_standoff_m == 0.6
    assert contour_of(b) == (["front", "left"], ["+x", "-y"], 0.3, 0.6)
    off = set_contour(b, [], [], 0.3, 0.6)
    assert off.robot_sides() == [] and off.fixed_standoff_m is None  # free search again
    with pytest.raises(ValueError):
        set_contour(b, ["front"], [], 0.6, 0.3)
    doc.set("axis", b)
    quads = band_quads(doc)
    assert len(quads) == 2  # one band per allowed part side
    lo = doc.part_mesh().bounds[0]
    T = doc.T_world_part()
    # the -y band runs from 0.3 m to 0.6 m off the part's -y face (part frame)
    q = next(q for q in quads if q[1] == "-y")[0]
    local = (q - T[:3, 3]) @ T[:3, :3]
    assert np.isclose(local[:, 1].max(), lo[1] - 0.3) and np.isclose(local[:, 1].min(), lo[1] - 0.6)


@pytest.mark.gui
def test_setup_panel_contour(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow
    from doc.plan import sites

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "mobile_lift")
        s = w.setup
        assert s.contour_box.isVisibleTo(s)
        orig = w.doc.get("axis")
        assert s.set_contour([], [], 0.3, 0.3)  # off: free search, no band
        assert w.doc.get("axis").robot_sides() == [] and w.view.band_actor is None
        assert type(sites(w.doc)).__name__ == "CarrierSites"
        assert s.set_contour(["back"], ["+x", "-x"], 0.25, 0.5)
        b = w.doc.get("axis")
        assert b.robot_sides() == ["back"] and b.max_standoff_m == 0.5
        assert type(sites(w.doc)).__name__ == "ContourSites"
        assert s.robot_side["back"].isChecked() and s.standoff_max.value() == pytest.approx(500)
        assert w.view.band_actor is not None
        assert w.view.band_actor not in w.view.actors["axis"]  # not a carrier body (playback, red)
        w.undo_stack.undo()
        w.undo_stack.undo()
        assert w.doc.get("axis") == orig
    finally:
        w.undo_stack.setClean()
        w.close()
