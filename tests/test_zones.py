"""GitHub #16: stay-out and reduced-speed zones get a name, a shape (box or cylinder) and sizes, typed
(Properties, Setup) or dragged by a handle on a face in the view."""

from pathlib import Path

import numpy as np
import pytest

from core.schema import Pose, Primitive

ROOT = Path(__file__).resolve().parents[1]


def _box(rz=0.0):
    return Primitive(
        name="z", shape="box", size=(0.5, 0.4, 1.0), attach="fixed", pose=Pose(xyz=(1, 2, 0), rpy=(0, 0, rz))
    )


def test_shape_and_sizes():
    from doc import zones as zs

    b = _box()
    assert zs.sizes(b) == {"length": 0.5, "width": 0.4, "height": 1.0}
    c = zs.set_shape(b, "cylinder")
    assert c.shape == "cylinder" and c.radius == pytest.approx(0.25) and c.height == 1.0
    assert zs.sizes(c) == {"diameter": pytest.approx(0.5), "height": 1.0}
    assert zs.set_shape(c, "box").size == pytest.approx((0.5, 0.5, 1.0))
    assert zs.set_size(b, "width", 0.9).size == pytest.approx((0.5, 0.9, 1.0))
    assert zs.set_size(c, "diameter", 1.2).radius == pytest.approx(0.6)
    with pytest.raises(ValueError):
        zs.set_size(b, "height", 0.005)
    with pytest.raises(ValueError):
        zs.set_size(b, "diameter", 1.0)  # not a size of a box
    assert zs.set_name(b, "  column  ").name == "column"


def test_face_drags_move_one_face():
    from doc import zones as zs

    b = _box(rz=np.pi / 2)  # local x along world y
    g = zs.drag_face(b, "+x", 0.2)
    assert g.size == pytest.approx((0.7, 0.4, 1.0))
    assert g.pose.xyz == pytest.approx((1.0, 2.1, 0.0))  # the -x face stays where it was
    g = zs.drag_face(b, "-x", 0.2)  # outward from the -x face
    assert g.size[0] == pytest.approx(0.7) and g.pose.xyz == pytest.approx((1.0, 1.9, 0.0))
    g = zs.drag_face(b, "+z", -0.3)
    assert g.size[2] == pytest.approx(0.7) and g.pose.xyz == pytest.approx((1, 2, 0))  # bottom stays
    g = zs.drag_face(b, "+y", -5.0)  # never below 10 mm, the -y face still in place
    assert g.size[1] == pytest.approx(0.01) and g.pose.xyz[0] == pytest.approx(1 + (0.4 - 0.01) / 2)
    c = zs.set_shape(b, "cylinder")
    g = zs.drag_face(c, "r", 0.1)
    assert g.radius == pytest.approx(0.35) and g.pose == c.pose
    names = [f for f, _p, _d in zs.face_handles(b)]
    assert names == ["+x", "-x", "+y", "-y", "+z"]
    assert [f for f, _p, _d in zs.face_handles(c)] == ["r", "+z"]
    f, p, d = zs.face_handles(b)[0]
    assert p == pytest.approx((1.0, 2.25, 0.5)) and d == pytest.approx((0, 1, 0))


def test_cylinder_zones_collide_and_slow():
    from core.speed_zones import share_at, speed_zones
    from core.stayout import obstacles
    from doc import zones as zs

    c = zs.new_zone([], "cylinder")
    (o,) = obstacles([c])
    assert np.allclose(o.mesh.extents, [2 * c.radius, 2 * c.radius, c.height], atol=0.02)
    s = zs.new_zone([], "cylinder", speed_pct=25.0)
    centre = np.asarray(s.pose.xyz) + [0, 0, s.height / 2]
    assert share_at(speed_zones([s]), [centre])[0] == pytest.approx(0.25)


@pytest.mark.gui
def test_zone_sizes_typed_and_dragged(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        s = w.setup
        i = s.add_stayout("cylinder")
        z = w.doc.get("stayouts")[i]
        assert z.shape == "cylinder"
        s.stayouts.setCurrentRow(i)
        ed = s.zone_editor
        assert ed.spins["diameter"].isVisibleTo(ed) and not ed.spins["length"].isVisibleTo(ed)
        ed.spins["diameter"].setValue(800)  # typed, mm
        assert w.doc.get("stayouts")[i].radius == pytest.approx(0.4)
        ed.shape.setCurrentIndex(ed.shape.findData("box"))
        assert w.doc.get("stayouts")[i].size == pytest.approx((0.8, 0.8, z.height))
        ed.name.setText("column")
        ed.name.editingFinished.emit()
        assert w.doc.get("stayouts")[i].name == "column"
        # Properties of the zone has the same editor
        w.tree.select(f"stayouts/{i}")
        w.show_properties(f"stayouts/{i}")
        assert w.props.zone_editor.isVisibleTo(w.props)
        w.props.zone_editor.spins["height"].setValue(1500)
        assert w.doc.get("stayouts")[i].size[2] == pytest.approx(1.5)
        # size handles in the view: one drag of the +x face is one undo step
        w.mover.attach(f"stayouts/{i}")
        assert w.mover.sizer.visible and len(w.mover.sizer.handles) == 5
        before = w.doc.get("stayouts")[i]
        n = w.undo_stack.count()
        w.mover.size_start("+x")
        w.mover.size_drag("+x", 0.11)
        w.mover.size_drag("+x", 0.2)
        w.mover.size_end()
        after = w.doc.get("stayouts")[i]
        assert after.size[0] == pytest.approx(before.size[0] + 0.2) and w.undo_stack.count() == n + 1
        b = max(a.GetBounds()[1] for a in w.view.actors["stayouts"])
        assert b == pytest.approx(after.pose.xyz[0] + after.size[0] / 2, abs=0.01)  # drawn bigger
        w.undo_stack.undo()
        assert w.doc.get("stayouts")[i] == before
    finally:
        w.undo_stack.setClean()
        w.close()
