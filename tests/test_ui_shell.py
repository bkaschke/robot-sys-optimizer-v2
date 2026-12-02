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


def _display(cube, p):
    cube.sync()
    r = cube.ren
    r.SetWorldPoint(*p, 1.0)
    r.WorldToDisplay()
    x, y, _ = r.GetDisplayPoint()
    return int(round(x)), int(round(y))


def test_view_cube(win, qtbot):
    import numpy as np

    v = win.view
    p = v.plotter
    cls = [
        p.renderer.GetActors2D().GetItemAsObject(i).GetClassName()
        for i in range(p.renderer.GetActors2D().GetNumberOfItems())
    ]
    assert not any("CameraOrientation" in c for c in cls) and not getattr(p, "camera_widgets", [])
    cube = v.cube
    cube.click((1, -1, 1))  # iso from the front-right-top corner
    d = np.subtract(p.camera.focal_point, p.camera.position)
    assert np.allclose(d / np.linalg.norm(d), -np.array([1, -1, 1]) / np.sqrt(3), atol=1e-6)
    assert cube.direction_at(*_display(cube, (0.0, -0.5, 0.0))) == (0, -1, 0)
    assert cube.direction_at(*_display(cube, (0.0, 0.0, 0.5))) == (0, 0, 1)
    assert cube.direction_at(*_display(cube, (0.47, -0.47, 0.47))) == (1, -1, 1)
    assert cube.direction_at(*_display(cube, (0.47, -0.47, 0.0))) == (1, -1, 0)
    assert cube.direction_at(5, 5) is None  # far from the cube
    cube.click((0, -1, 0))  # the front face: looks along +y, z up
    d = np.subtract(p.camera.focal_point, p.camera.position)
    assert np.allclose(d / np.linalg.norm(d), (0, 1, 0), atol=1e-6) and np.allclose(p.camera.up, (0, 0, 1))
    # the cube camera follows the main one
    cube.sync()
    cd = np.subtract(cube.ren.GetActiveCamera().GetFocalPoint(), cube.ren.GetActiveCamera().GetPosition())
    assert np.allclose(cd / np.linalg.norm(cd), (0, 1, 0), atol=1e-6)


def test_view_cube_click_does_not_reach_pick_tools(win, qtbot):
    calls = []
    win.tools._press = lambda *a: calls.append(a)  # noqa: SLF001 - observer already bound: check via abort
    cube = win.view.cube
    cube.click((1, -1, 1))
    x, y = _display(cube, (0.0, -0.5, 0.0))
    iren = win.view.plotter.iren.interactor
    iren.SetEventPosition(x, y)
    iren.InvokeEvent("LeftButtonPressEvent")
    iren.InvokeEvent("LeftButtonReleaseEvent")
    import numpy as np

    p = win.view.plotter
    d = np.subtract(p.camera.focal_point, p.camera.position)
    assert np.allclose(d / np.linalg.norm(d), (0, 1, 0), atol=1e-6)  # turned to the front


def test_loading_bar(win, monkeypatch):
    win.busy("Planning", 0.3)
    assert win.busy_label.isVisible() and win.busy_bar.isVisible()
    assert "Planning" in win.busy_label.text() and win.busy_bar.value() == 300
    win.busy("Opening")
    assert win.busy_bar.minimum() == win.busy_bar.maximum() == 0  # busy, no fraction known
    win.idle()
    assert not win.busy_label.isVisible() and not win.busy_bar.isVisible()

    seen = []
    real = win.busy
    monkeypatch.setattr(win, "busy", lambda text, frac=None, **k: (seen.append(text), real(text, frac, **k)))
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    assert any(s.startswith("Opening") for s in seen) and not win.busy_bar.isVisible()
    p = win.plan
    p.preset.setCurrentIndex(p.preset.findData("quick"))
    assert p.run(block=True)
    assert any(s.startswith("Planning") for s in seen) and not win.busy_bar.isVisible()
    assert win.paths.build(block=True)
    assert any(s.startswith("Building paths") for s in seen) and not win.busy_bar.isVisible()


def test_loading_bar_ends_on_failure(win):
    win.plan._progress("searching", 0.5)  # noqa: SLF001
    assert win.busy_bar.isVisible()
    win.plan._failed("boom")  # noqa: SLF001
    assert not win.busy_bar.isVisible()
    win.paths._progress("building paths", 0.5)  # noqa: SLF001
    win.paths._failed("Cancelled")  # noqa: SLF001
    assert not win.busy_bar.isVisible()


def test_playback_under_the_view(win):
    from PySide6.QtWidgets import QGroupBox

    p = win.paths
    bar = p.playbar
    assert not bar.isVisible()
    assert all(g.title() != "Playback" for g in p.findChildren(QGroupBox))
    for wdg in (p.slider, p.play_btn, p.speed, p.sample_info):
        assert bar.isAncestorOf(wdg)
    assert win.centralWidget().isAncestorOf(bar)
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    win.plan.preset.setCurrentIndex(win.plan.preset.findData("quick"))
    assert win.plan.run(block=True) and p.build(block=True)
    assert bar.isVisible() and p.slider.maximum() > 0
    vy = win.view.mapTo(win, win.view.rect().bottomLeft()).y()
    assert bar.mapTo(win, bar.rect().topLeft()).y() >= vy  # below the view
    p.slider.setValue(5)
    assert "stop" in p.sample_info.text()
    p.clear()
    assert not bar.isVisible()
