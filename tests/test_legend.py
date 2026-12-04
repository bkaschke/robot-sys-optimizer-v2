"""Colour key in the 3D view (review round 2026-12-02): says what the colours shown mean."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.gui
ROOT = Path(__file__).resolve().parents[1]


def test_colour_key(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        w.doc.set("results", [])
        key = w.view.legend
        assert key.isVisible() and "Target" in key.text()
        p = w.plan
        p.preset.setCurrentIndex(p.preset.findData("quick"))
        p.max_stations.setValue(1)
        assert p.run(block=True)
        assert "Stop 1" in key.text() and "Not reached" in key.text()
        w.set_advanced(True)
        p._overlays()
        assert "out of reach" in key.text()
        p.score_by.setCurrentIndex(p.score_by.findData("clearance"))
        p.show_cov.setChecked(True)
        assert "Clearance" in key.text() and "mm" in key.text()
        w.legend_action.trigger()
        assert not key.isVisible()
        w.legend_action.trigger()
        assert key.isVisible()
    finally:
        w.set_advanced(False)
        w.undo_stack.setClean()
        w.close()


def test_compact_key_collapses_and_moves(qtbot, monkeypatch):
    """GitHub #13: a compact key (two columns when long), a title row whose -/+ collapses / opens it,
    and Move to corner; both saved per user."""
    from PySide6.QtWidgets import QMessageBox

    from app.legend import CORNERS, ROW_PX, ViewLegend
    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        key = w.view.legend
        key.set([("#ff0000", f"Stop {i + 1}") for i in range(10)])
        assert key.columns() == 2 and key.box_px()[1] <= 5 * ROW_PX + 8
        assert key.isVisible() and "Stop 10" in key.text()
        x, y = key.title_center()
        iren = w.view.plotter.iren.interactor
        iren.SetEventPosition(x, y)
        iren.InvokeEvent("LeftButtonPressEvent")
        iren.InvokeEvent("LeftButtonReleaseEvent")
        assert key.collapsed and not key.box_shown() and "[+]" in key.title_text()
        key.toggle()
        assert not key.collapsed and key.box_shown() and "[-]" in key.title_text()
        texts = [a.text() for a in key.menu_actions(w)]
        assert all(f"Move to {c}" in texts for c in CORNERS)
        key.move_to("upper right")
        cube = w.view.cube
        cube.sync()
        cw, ch = w.view.plotter.ren_win.GetSize()
        cube_bottom = cube.ren.GetViewport()[1] * ch
        assert key.title_center()[1] < cube_bottom  # not over the view cube
        key.toggle()
        again = ViewLegend(w.view.plotter)  # read back from the user's settings
        assert again.corner == "upper right" and again.collapsed
        again.close()
        key.toggle()
        key.move_to("lower left")
    finally:
        w.undo_stack.setClean()
        w.close()
