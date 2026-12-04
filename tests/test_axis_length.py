"""GitHub #14 / Q1: Adaptive length lengthens a rail or gantry to the part; off, the plan says how
many points the axis length left out of reach."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _short_rail():
    from doc.files import open_project
    from doc.system import set_range

    doc = open_project(ROOT / "examples" / "rail_long_part")
    base, s = set_range(doc.get("axis"), doc.get("system"), "x", -0.5, 0.5)
    doc.set("axis", base)
    doc.set("system", s)
    return doc


def test_needed_and_adapted():
    from doc.axis_length import adapted, needed

    doc = _short_rail()
    need = needed(doc)
    assert "x" in need and need["x"][0] < -0.5 and need["x"][1] > 0.5
    assert adapted(doc) is None  # off by default
    doc.set("system", doc.get("system").model_copy(update={"adaptive_length": True}))
    base, s = adapted(doc)
    assert base.joints.x == need["x"] and s.adaptive_length
    assert base.axis_length_m["x"] > doc.get("axis").axis_length_m["x"]  # the rail body follows


def test_short_note():
    from doc.axis_length import short_ids, short_note
    from doc.plan import world_targets

    doc = _short_rail()
    t = world_targets(doc)
    far = [int(i) for i, p in zip(t.ids, t.P_world, strict=True) if abs(p[0]) > 2.6]
    assert far and short_ids(doc, far) == far
    assert "too short" in short_note(doc, far) and "Adaptive length" in short_note(doc, far)
    doc.set("system", doc.get("system").model_copy(update={"adaptive_length": True}))
    assert short_note(doc, far) == ""


@pytest.mark.gui
def test_plan_panel_adaptive(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow
    from doc.system import set_range

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        p = w.plan
        assert p.adaptive.isVisibleTo(p)  # a rail
        base, s = set_range(w.doc.get("axis"), w.doc.get("system"), "x", -0.5, 0.5)
        w.doc.set("axis", base)
        w.doc.set("system", s)
        p.adaptive.setChecked(True)
        assert w.doc.get("system").adaptive_length
        p._adapt_axis()
        assert w.doc.get("axis").joints.x[1] > 0.5
        w.undo_stack.undo()
        assert w.doc.get("axis").joints.x == (-0.5, 0.5)
    finally:
        w.undo_stack.setClean()
        w.close()
