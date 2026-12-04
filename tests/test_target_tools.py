"""Target editing tools in the Targets panel (user, 2026-12-02)."""

import pytest

pytestmark = pytest.mark.gui
EDIT = ("Brush +", "Brush −", "Fill +", "Fill −", "Add point", "Delete points")


@pytest.fixture
def win(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    yield w
    w.undo_stack.setClean()
    w.close()


def test_toolbars_keep_orbit_and_face_only(win):
    names = {a.text() for a in win.toolbar.actions()}
    assert {"Orbit", "Face"} <= names
    assert not names & set(EDIT)


def test_targets_panel_buttons(win):
    b = win.targets.tool_buttons
    assert set(b) == set(EDIT) | {"Select points", "Brush points", "Delete selected"}  # GitHub #3
    b["Fill +"].click()
    assert win.tools.mode == "Fill +" and b["Fill +"].isChecked()
    b["Delete points"].click()
    assert win.tools.mode == "Delete points"
    assert b["Delete points"].isChecked() and not b["Fill +"].isChecked()
    win.mode_actions["Orbit"].trigger()
    assert win.tools.mode == "Orbit" and not any(x.isChecked() for x in b.values())
