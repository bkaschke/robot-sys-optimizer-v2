"""Review round 2026-12-02: dark mode by default, unreached points stand out (by reason in Advanced
mode), a target size setting, Studies add parts only."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_dark_by_default():
    from app.graphics import store
    from app.theme import KEY, saved_dark

    store().remove(KEY)
    assert saved_dark()


def test_unreached_colours():
    from doc.colors import PALETTE, REASON_COLORS, UNREACHED, unreached_color

    assert UNREACHED not in PALETTE and UNREACHED.lower() == "#ff00ff"
    from core.feasibility import STAGES

    assert set(REASON_COLORS) == set(STAGES)  # one colour per reason a point is unreached
    assert len(set(REASON_COLORS.values())) == len(STAGES) and not set(REASON_COLORS.values()) & set(PALETTE)
    assert unreached_color("collision", False) == UNREACHED
    assert unreached_color("collision", True) == REASON_COLORS["collision"]
    assert unreached_color("", True) == UNREACHED


@pytest.mark.gui
def test_target_size_and_reason_colours(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.graphics_dialog import GraphicsDialog
    from app.main_window import MainWindow
    from doc.colors import PALETTE

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        v = w.view
        before = v.target_size_m
        dlg = GraphicsDialog(w)
        dlg.target_size.setValue(300)
        assert v.target_size_m == pytest.approx(3 * before)
        dlg.reject()
        assert v.target_scale == pytest.approx(1.0)
        dlg = GraphicsDialog(w)
        dlg.target_size.setValue(200)
        dlg.accept()
        assert GraphicsDialog(w).target_size.value() == 200
        dlg.target_size.setValue(100)
        dlg.accept()

        w.set_advanced(True)
        w.plan.preset.setCurrentIndex(w.plan.preset.findData("quick"))
        w.plan.max_stations.setValue(1)
        assert w.plan.run(block=True)
        sol = w.doc.get("results")[0]
        assert sol.unreached  # one stop leaves points out of reach: coloured by why
        res = w.plan.point_results[sol.key]
        pid = int(sol.unreached[0])
        col = v.target_colors[pid]
        assert col not in PALETTE
        from doc.colors import unreached_color

        assert col == unreached_color(res[pid].reason, True)
    finally:
        w.set_advanced(False)
        w.undo_stack.setClean()
        w.close()


@pytest.mark.gui
def test_studies_parts_only(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox, QPushButton

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    try:
        texts = [b.text() for b in w.study.findChildren(QPushButton)]
        assert "Add parts..." in texts and not any("andrel" in t for t in texts)
        assert not hasattr(w.study, "add_mandrels")
    finally:
        w.close()
