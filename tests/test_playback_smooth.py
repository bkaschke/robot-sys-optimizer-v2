"""Playback moves the drawn carrier (AMR, lift, rail) instead of rebuilding it every frame
(user, 2026-12-02: the mobile robot stuttered)."""

import time
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.gui
def test_carrier_moved_not_rebuilt(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "mobile_lift")
        v = w.view
        c = w.doc.carrier()
        v0 = c.values_for_base(w.doc.T_world_base())
        T0 = w.doc.T_world_base()
        v.show_sample(None, v0, T0)
        before = list(v.actors["axis"])
        assert before
        m0 = [np.array(a.user_matrix) for a in before]
        v1 = {k: (x + 0.3 if k in ("x", "y") else x) for k, x in v0.items()}
        t = time.perf_counter()
        for _ in range(20):
            v.show_sample(None, v1, T0)
        per_frame = (time.perf_counter() - t) / 20
        assert v.actors["axis"] == before  # the same actors, moved
        moved = [not np.allclose(np.array(a.user_matrix), m) for a, m in zip(before, m0, strict=True)]
        assert any(moved)
        assert per_frame < 0.25, per_frame
    finally:
        w.undo_stack.setClean()
        w.close()


def test_primitive_meshes_cached_as_copies(monkeypatch):
    """Carrier box / cylinder bodies are made once per size (playback asks for them every frame);
    each caller gets its own copy."""
    import trimesh

    from core import carrier
    from core.schema import Primitive

    made = []
    real = trimesh.creation.cylinder
    monkeypatch.setattr(trimesh.creation, "cylinder", lambda **k: made.append(1) or real(**k))
    carrier._primitive.cache_clear()
    p = Primitive(shape="cylinder", radius=0.123, height=0.456)
    a, b = carrier.primitive_mesh(p), carrier.primitive_mesh(p)
    assert len(made) == 1 and a is not b
    a.apply_translation((1, 0, 0))
    assert np.allclose(carrier.primitive_mesh(p).bounds, b.bounds)
