"""GitHub #1: part units and a custom scale, at import and later (one undo step that keeps the
targets on the surface)."""

from pathlib import Path

import numpy as np
import pytest

from core.schema import load_project
from doc.commands import SetItems
from doc.document import Document

EX = Path(__file__).resolve().parents[1] / "examples" / "rail_long_part"


@pytest.fixture
def doc() -> Document:
    return Document(load_project(EX / "project.json"), folder=EX)


def test_size_text_and_factor(doc):
    from doc.part_units import factor, size_text, sizes

    assert size_text(np.array([2.4, 0.9, 0.1])) == "2.40 m × 0.90 m × 0.10 m"
    assert size_text(np.array([0.12, 0.05, 0.01])) == "120 mm × 50 mm × 10 mm"
    part = doc.get("part")
    assert factor(part, step=False) == 1.0 and factor(part.model_copy(update={"units": "mm"}), False) == 1e-3
    assert factor(part.model_copy(update={"units": "in", "scale": 2.0}), False) == pytest.approx(0.0508)
    assert factor(part.model_copy(update={"units": "in", "scale": 2.0}), True) == 2.0  # STEP: scale only
    s = sizes(doc)
    ex = doc.part_mesh().extents
    assert np.allclose(s["m"], ex) and np.allclose(s["mm"], ex * 1e-3) and np.allclose(s["in"], ex * 0.0254)


def test_rescale_keeps_targets_on_the_part(doc):
    from doc.part_units import rescaled

    ex0 = doc.part_mesh().extents.copy()
    P0 = np.array([p.p for p in doc.get("targets").points])
    values = rescaled(doc, "m", 2.0)
    cmd = SetItems(doc, values, "Units")
    cmd.redo()
    assert doc.get("part").scale == 2.0
    assert np.allclose(doc.part_mesh().extents, 2 * ex0)
    P1 = np.array([p.p for p in doc.get("targets").points])
    assert np.allclose(P1, 2 * P0)  # still on the surface (part frame)
    cmd.undo()
    assert np.allclose(doc.part_mesh().extents, ex0) and doc.get("part").scale == 1.0
    assert rescaled(doc, "m", 1.0) == {}  # nothing to change


@pytest.mark.gui
def test_units_dialog_and_menu(qtbot, monkeypatch):
    from PySide6.QtWidgets import QDialog, QMessageBox

    from app.main_window import MainWindow
    from app.part_units_dialog import UnitsDialog

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    try:
        assert w.open_folder(EX)
        ex0 = w.doc.part_mesh().extents.copy()
        d = UnitsDialog(w, w.doc)
        assert d.units.count() == 3 and d.values() == ("m", 1.0) and " m" in d.size.text()
        d.units.setCurrentIndex(d.units.findData("mm"))
        assert "mm" in d.size.text()  # the size follows the choice
        d.close()

        def accept(self):
            self.units.setCurrentIndex(self.units.findData("m"))
            self.scale.setValue(0.5)
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(UnitsDialog, "exec", accept)
        act = next(a for a in w.tree.context_actions("part") if a.text() == "Units / scale...")
        act.trigger()
        assert np.allclose(w.doc.part_mesh().extents, ex0 / 2)
        assert "Units" in w.undo_stack.undoText()
        w.undo_stack.undo()
        assert np.allclose(w.doc.part_mesh().extents, ex0)
    finally:
        w.undo_stack.setClean()
        w.close()
