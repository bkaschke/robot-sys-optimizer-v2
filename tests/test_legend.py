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
