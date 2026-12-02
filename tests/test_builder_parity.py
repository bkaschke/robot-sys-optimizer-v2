"""Builder parity (phase 14 task 14): contacts, STEP coordinate systems, collision preview and
Check, Open package."""


import pytest

from core.schema import Pose
from core.urdf_package import Part


def _tool():
    from doc.builder import Builder

    b = Builder("tool", "probe")
    b.add(Part(name="body", stage="tool", shape="cylinder", radius=0.03, height=0.2))
    b.add(Part(name="tip", stage="tool", shape="box", size=(0.02, 0.02, 0.05), pose=Pose(xyz=(0, 0, 0.2))))
    return b


def test_contacts_and_datums_round_trip(tmp_path):
    from doc.builder import Builder

    b = _tool()
    b.set_contacts(0, ["tip", "ghost"])
    assert b.pkg.tcps[0].contact_parts == ["tip"]
    b.set_datums(1, {"CS_TIP": Pose(xyz=(0, 0, 0.025))})
    assert b.datum_names() == ["tip: CS_TIP"]
    f = b.tcp_from_datum("tip: CS_TIP")
    assert f.pose.xyz == pytest.approx((0, 0, 0.225))
    b.set_contacts(1, ["tip"])
    folder = tmp_path / "probe"
    b.write(folder)
    c = Builder()
    urdf = c.open(folder, tmp_path / "work")
    assert urdf.is_file()
    assert c.pkg.name == "probe" and c.pkg.kind == "tool"
    assert {t.name: t.contact_parts for t in c.pkg.tcps} == {"tcp": ["tip"], "CS_TIP": ["tip"]}
    assert c.datum_names() == ["tip: CS_TIP"]
    c.write(tmp_path / "again")  # an opened package saves again (its meshes found)
    with pytest.raises(ValueError):
        c.tcp_from_datum("tip: nope")
    with pytest.raises(ValueError):
        c.open(tmp_path / "missing", tmp_path / "work")


@pytest.mark.gui
def test_builder_panel(qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        w.set_advanced(True)
        bp = w.builder
        bp.b = _tool()
        bp._load()
        bp.set_contact("tip", True)
        assert bp.b.pkg.tcps[0].contact_parts == ["tip"]
        assert not bp.contacts.isHidden() or not w.advanced
        bp.show_collision.setChecked(True)
        assert bp.collision_actors()
        text = bp.run_check()
        assert "OK" in text or "problem" in text
        folder = bp.save(tmp_path / "probe")
        assert folder is not None
        bp.b = _tool()
        assert bp.open_package(tmp_path / "probe")
        assert bp.b.pkg.tcps[0].contact_parts == ["tip"]
        assert bp.name.text() == "probe"
    finally:
        w.set_advanced(False)
        w.undo_stack.setClean()
        w.close()
