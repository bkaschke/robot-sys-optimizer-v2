"""Find the rail / gantry position (phase 13 task 4)."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def found():
    from doc.files import open_project
    from doc.frame import find_frames
    from opt.frame_place import FrameSettings

    d = open_project(ROOT / "examples" / "rail_long_part")
    rows = find_frames(d, FrameSettings(top=2, refine=False, z_steps=1))
    return d, rows


def test_frames_found_best_first(found):
    d, rows = found
    assert rows and all(r.base is not None and r.text for r in rows)
    good = [r for r in rows if r.plans]
    assert good and good == sorted(good, key=lambda r: (-r.reached, r.cost))
    assert d.get("axis") is not None and not d.get("results")  # the project is not changed by the search


def test_use_frame_is_one_step(found):
    from doc.frame import use_frame

    d, rows = found
    vals = use_frame(d, rows[0])
    assert set(vals) == {"axis", "robot", "results"} and vals["axis"] == rows[0].base and vals["results"]


@pytest.mark.gui
def test_plan_panel_button(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        w.new_document()
        assert not w.plan.frame_btn.isEnabled() and w.plan.frame_btn.toolTip()
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        assert w.plan.frame_btn.isEnabled()
        from opt.frame_place import FrameSettings

        assert w.plan.find_frames(block=True, settings=FrameSettings(top=1, refine=False, z_steps=1))
        t = w.plan.frame_table
        assert t.rowCount() >= 1
        axis0, n = w.doc.get("axis"), w.undo_stack.count()
        assert w.plan.use_frame(0)
        assert w.undo_stack.count() == n + 1 and w.doc.get("results")
        w.undo_stack.undo()
        assert w.doc.get("axis") == axis0
    finally:
        w.undo_stack.setClean()
        w.close()
