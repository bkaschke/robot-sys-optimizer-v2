"""app.viewport (design 6.4): the document drawn in 3D, item refresh, graphics presets, views."""

from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.gui

EX = Path(__file__).resolve().parents[1] / "examples" / "rail_long_part"


@pytest.fixture
def view(qtbot):
    from app.viewport import Viewport
    from doc.files import open_project

    v = Viewport()
    qtbot.addWidget(v)
    v.resize(640, 480)
    v.show()
    v.set_document(open_project(EX))
    yield v
    v.close()


def test_items_drawn(view):
    for k in ("part", "robot", "axis", "targets"):
        assert view.actors[k], k


def test_part_refresh_moves_actor(view):
    doc = view.doc
    part = doc.get("part")
    xyz = list(part.pose.xyz)
    xyz[0] += 0.25
    doc.set("part", part.model_copy(update={"pose": part.pose.model_copy(update={"xyz": tuple(xyz)})}))
    view.refresh("part")
    M = np.array([[view.actors["part"][0].user_matrix[i, j] for j in range(4)] for i in range(4)])
    assert np.allclose(M, doc.T_world_part())


def test_graphics_presets(view):
    from app.graphics import PRESETS

    for name in ("Performance", "Quality", "Balanced"):
        view.apply_graphics(PRESETS[name])


def test_top_view(view):
    view.view("top")
    cam = view.plotter.camera
    d = np.asarray(cam.focal_point) - np.asarray(cam.position)
    assert np.allclose(d / np.linalg.norm(d), (0, 0, -1), atol=1e-6)


def test_hide(view):
    view.set_visible("robot", False)
    assert not any(a.GetVisibility() for a in view.actors["robot"])
