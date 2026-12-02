"""Graphics settings dialog (design 6.4): preset + switches, Custom, Cancel, frame rate."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.gui
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def win(qtbot):
    from app.main_window import MainWindow

    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    yield w
    w.undo_stack.setClean()
    w.close()


def test_cancel_restores(win):
    from app.graphics import PRESETS
    from app.graphics_dialog import GraphicsDialog

    win.set_preset("Performance")
    d = GraphicsDialog(win)
    d.preset.setCurrentText("Quality")
    assert win.view.graphics == PRESETS["Quality"]  # previewed live
    d.reject()
    assert win.view.graphics == PRESETS["Performance"]


def test_custom_saved_and_loaded(win):
    from app.graphics import PRESETS, load_settings
    from app.graphics_dialog import GraphicsDialog

    win.set_preset("Balanced")
    d = GraphicsDialog(win)
    d.switches["shadows"].setChecked(True)
    d.switches["transparency"].setChecked(True)
    assert d.preset.currentText() == "Custom"
    d.accept()
    name, gs = load_settings()
    assert name == "Custom" and gs.shadows and gs.transparency
    assert gs.aa == PRESETS["Balanced"].aa
    assert win.view.graphics == gs


def test_frame_rate(win):
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    from app.graphics_dialog import GraphicsDialog

    d = GraphicsDialog(win)
    fps = d.measure()
    assert fps > 0 and "frames" in d.fps.text()
    d.reject()


def test_settings_stay_out_of_the_registry():
    from app.graphics import store

    assert store().fileName().lower().endswith(".ini")  # tests/conftest.py: never the user's registry


def test_shadows_draw_no_edge_lines(win):
    """VTK's shadow pass cannot draw lines (shader error 'vertexVC' undeclared): no feature edges
    while shadows are on, and the Quality preset keeps the edges instead of shadows."""
    from dataclasses import replace

    from app.graphics import PRESETS
    from app.graphics_dialog import GraphicsDialog

    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    assert PRESETS["Quality"].edges and not PRESETS["Quality"].shadows
    win.view.apply_graphics(replace(PRESETS["Balanced"], shadows=True))
    assert win.view._edges_actor is None
    win.view.apply_graphics(PRESETS["Balanced"])
    assert win.view._edges_actor is not None
    d = GraphicsDialog(win)
    d.switches["shadows"].setChecked(True)
    assert not d.switches["edges"].isEnabled()
    d.reject()
