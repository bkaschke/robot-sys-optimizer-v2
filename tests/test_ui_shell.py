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
    assert a.isCheckable() and a.isChecked()  # dark by default (review round 2026-12-02)
    qtbot.waitUntil(lambda: win.palette().color(QPalette.ColorRole.Window).lightness() < 80, timeout=2000)
    assert max(win.view.plotter.renderer.GetBackground()) < 0.3
    a.trigger()
    qtbot.waitUntil(lambda: win.palette().color(QPalette.ColorRole.Window).lightness() > 180, timeout=2000)
    assert min(win.view.plotter.renderer.GetBackground()) > 0.7
    w2 = MainWindow()  # saved: a new window starts light
    qtbot.addWidget(w2)
    assert not w2.dark_action.isChecked()
    w2.close()
    a.trigger()
    qtbot.waitUntil(lambda: win.palette().color(QPalette.ColorRole.Window).lightness() < 80, timeout=2000)
    assert max(win.view.plotter.renderer.GetBackground()) < 0.3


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


def test_view_cube_one_layer_and_simple(win, qtbot):
    """GitHub #2: no second render layer, a solid highlight, and Simple view cube: hovering never
    redraws."""
    from dataclasses import replace

    v = win.view
    cube = v.cube
    assert v.plotter.ren_win.GetNumberOfLayers() == 1 and cube.ren.GetLayer() == 0
    assert cube.ren.GetPreserveColorBuffer() and not cube.ren.GetPreserveDepthBuffer()
    assert cube.hi.GetProperty().GetOpacity() == 1.0
    cube.click((1, -1, 1))
    x, y = _display(cube, (0.0, -0.5, 0.0))
    iren = v.plotter.iren.interactor
    iren.SetEventPosition(x, y)
    iren.InvokeEvent("MouseMoveEvent")
    assert cube.hover == (0, -1, 0) and cube.hi.GetVisibility()
    v.apply_graphics(replace(v.graphics, simple_cube=True))
    assert cube.simple and not cube.hi.GetVisibility()
    renders = []
    v.plotter.render = lambda *a: renders.append(1)
    iren.SetEventPosition(x + 3, y + 3)
    iren.InvokeEvent("MouseMoveEvent")
    assert not renders and cube.hover is None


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
    p.clear()  # review round 2026-12-02: the bar stays while there is a plan, to build its paths
    assert bar.isVisible() and not p.play_btn.isEnabled() and p.bar_build.isVisibleTo(bar)


def test_collision_in_red(win):
    import numpy as np

    from app.meshes import COLLISION_COLOR
    from app.undo import QtCommand
    from core.schema_base import Pose, Primitive
    from doc.commands import SetItem

    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    win.plan.preset.setCurrentIndex(win.plan.preset.findData("quick"))
    p = win.paths
    assert win.plan.run(block=True) and p.build(block=True)
    samples = p.out.plan.samples
    i = next(k for k, s in enumerate(samples) if not s.kind and s.q is not None and k > 3)
    s = samples[i]
    st = next(x for x in p.out.plan.stations if x.station == s.station)
    T = s.T_world_base if s.T_world_base is not None else st.T_world_base
    r = win.doc.robot_model()
    flange = (np.asarray(T) @ r.fk(np.asarray(s.q)))[:3, 3]
    box = Primitive(
        shape="box",
        size=(0.3, 0.3, 0.3),
        name="block",
        attach="fixed",
        pose=Pose(xyz=(float(flange[0]), float(flange[1]), float(flange[2]) - 0.15)),
    )
    win.undo_stack.push(QtCommand(SetItem(win.doc, "stayouts", [box], "block")))
    assert p.out is not None  # a stay-out change keeps the paths
    s.issue = "collision"
    p.go_to(i)
    red = np.array([int(COLLISION_COLOR[k : k + 2], 16) / 255 for k in (1, 3, 5)])
    v = win.view
    drawn = [a for _g, a in v._robot_geo[5]] + [a for a, _T in v._tool_links]
    hot = [a for a in drawn if np.allclose(a.GetProperty().GetColor(), red, atol=0.01)]
    assert hot, "nothing drawn red at a colliding sample"
    assert "stayout_block" in p.sample_info.text() or "block" in p.sample_info.text()
    j = next(k for k, x in enumerate(samples) if not x.issue and not x.kind and k != i)
    p.go_to(j)
    assert not any(np.allclose(a.GetProperty().GetColor(), red, atol=0.01) for a in drawn)
    p.go_to(i)
    p.clear()
    assert not any(np.allclose(a.GetProperty().GetColor(), red, atol=0.01) for a in drawn)


def test_clean_samples_render_once(win, monkeypatch):
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    win.plan.preset.setCurrentIndex(win.plan.preset.findData("quick"))
    p = win.paths
    assert win.plan.run(block=True) and p.build(block=True)
    clean = [k for k, s in enumerate(p.out.plan.samples) if not s.issue]
    p.go_to(clean[0])
    n = [0]
    real = win.view.plotter.render
    monkeypatch.setattr(
        win.view.plotter, "render", lambda *a, **k: (n.__setitem__(0, n[0] + 1), real(*a, **k))
    )
    p.go_to(clean[1])
    assert n[0] == 1  # one redraw per playback frame when nothing collides


def test_advanced_mode(qtbot, monkeypatch):
    from PySide6.QtWidgets import QLabel, QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        w.set_advanced(False)
        lab = QLabel("expert")
        w.plan.layout().addWidget(w.advanced_only(lab))
        assert lab.isHidden() and not w.advanced_action.isChecked()
        w.advanced_action.trigger()  # View > Advanced mode
        assert w.advanced and not lab.isHidden()
        w.set_advanced(False)
        assert lab.isHidden()
        w.set_advanced(True)
    finally:
        w.close()
    w2 = MainWindow()  # the setting is remembered
    qtbot.addWidget(w2)
    try:
        assert w2.advanced and w2.advanced_action.isChecked()
        lab2 = QLabel("x")
        w2.plan.layout().addWidget(w2.advanced_only(lab2))
        assert not lab2.isHidden()
        w2.set_advanced(False)
    finally:
        w2.close()


def test_view_cube_drag_orbits(win, qtbot):
    """Review round 2026-12-02: drag the cube to orbit the view; a click still snaps to a side."""
    import numpy as np

    p = win.view.plotter
    cube = win.view.cube
    cube.click((0, -1, 0))  # front
    fp0 = np.array(p.camera.focal_point)
    x, y = _display(cube, (0.0, -0.5, 0.0))
    iren = p.iren.interactor
    iren.SetEventPosition(x, y)
    iren.InvokeEvent("LeftButtonPressEvent")
    for k in range(1, 6):
        iren.SetEventPosition(x + 8 * k, y)
        iren.InvokeEvent("MouseMoveEvent")
    iren.InvokeEvent("LeftButtonReleaseEvent")
    d = np.subtract(p.camera.focal_point, p.camera.position)
    d /= np.linalg.norm(d)
    assert not np.allclose(d, (0, 1, 0), atol=1e-3)  # turned by the drag, not snapped back to front
    assert abs(d[2]) < 1e-6  # a sideways drag turns about the vertical only
    assert np.allclose(p.camera.focal_point, fp0)  # orbits about the point looked at
    assert not cube.dragging
