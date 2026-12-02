"""Phase 12 UI clean-up (user, 2026-12-02)."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.gui
ROOT = Path(__file__).resolve().parents[1]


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


def test_no_workspace_tabs_one_toolbar(win, qtbot):
    from PySide6.QtWidgets import QTabBar, QToolBar

    assert not hasattr(win, "workspaces")
    assert not win.centralWidget().findChildren(QTabBar)
    bars = [b for b in win.findChildren(QToolBar) if b.isVisible()]
    assert len(bars) == 1 and bars[0] is win.toolbar
    names = [a.text() for a in win.toolbar.actions() if a.text()]
    assert names == ["Fit", "Iso", "Top", "Front", "Right", "Orbit", "Face"]


def test_builder_dock_isolates_the_view(win, qtbot):
    win.docks["Builder"].raise_()
    qtbot.waitUntil(lambda: win.view.isolated, timeout=2000)
    win.docks["Targets"].raise_()
    qtbot.waitUntil(lambda: not win.view.isolated, timeout=2000)


def test_walkthrough_raises_quote(win, qtbot):
    win.docks["Targets"].raise_()
    win.new_document()
    win.walk.set_on(True)
    qtbot.waitUntil(lambda: not win.docks["Quote"].visibleRegion().isEmpty(), timeout=2000)
    win.walk.set_on(False)


def test_properties_from_tree_context_menu(win):
    assert "Properties" not in win.docks
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    acts = {a.text(): a for a in win.tree.context_actions("part")}
    assert "Properties..." in acts
    acts["Properties..."].trigger()
    dlg = win.props_dialog
    assert dlg.isVisible() and not dlg.isModal() and win.props.item == "part"
    assert "Part" in dlg.windowTitle()
    n = win.undo_stack.count()
    win.props.fields["x"].setValue(win.props.fields["x"].value() + 10.0)
    assert win.undo_stack.count() == n + 1
    {a.text(): a for a in win.tree.context_actions("robot")}["Properties..."].trigger()
    assert win.props.item == "robot" and "Robot" in dlg.windowTitle()
    hide = {a.text(): a for a in win.tree.context_actions("part")}.get("Hide")
    assert hide is not None
    hide.trigger()
    assert not win.view.part_actor.GetVisibility()


def test_dark_mode(win, qtbot):
    from PySide6.QtGui import QPalette

    from app.main_window import MainWindow

    a = win.dark_action
    assert a.isCheckable() and not a.isChecked()
    a.trigger()
    qtbot.waitUntil(lambda: win.palette().color(QPalette.ColorRole.Window).lightness() < 80, timeout=2000)
    bg = win.view.plotter.renderer.GetBackground()
    assert max(bg) < 0.3
    w2 = MainWindow()  # saved: a new window starts dark
    qtbot.addWidget(w2)
    assert w2.dark_action.isChecked()
    w2.close()
    a.trigger()
    qtbot.waitUntil(lambda: win.palette().color(QPalette.ColorRole.Window).lightness() > 180, timeout=2000)
    assert min(win.view.plotter.renderer.GetBackground()) > 0.7
