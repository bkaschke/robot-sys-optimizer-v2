"""Screenshots and screen recording (phase 15)."""

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_timeline_holds_frames():
    from app.encode_video import timeline

    # captured at 0, 0.1 and 0.5 s: at 10 fps the second frame is held until 0.5 s
    assert timeline([0.0, 0.1, 0.5], 10) == [0, 1, 1, 1, 1, 2]
    assert timeline([], 10) == []


def _frames(folder: Path, sizes):
    from PIL import Image

    lines = []
    for i, (w, h) in enumerate(sizes):
        name = f"f{i:06d}.png"
        Image.fromarray(np.full((h, w, 3), 40 * i, np.uint8)).save(folder / name)
        lines.append(f"{name} {i * 0.2:.4f}")
    (folder / "frames.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_encoder_process_writes_mp4_and_gif(tmp_path):
    _frames(tmp_path, [(101, 61), (101, 61), (120, 80), (101, 61)])  # odd size, one resized frame
    for out in (tmp_path / "v.mp4", tmp_path / "v.gif"):
        r = subprocess.run(
            [sys.executable, "-m", "app.encode_video", str(tmp_path), str(out), "15"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=300,
        )
        assert r.returncode == 0, r.stderr
        assert out.is_file() and out.stat().st_size > 0
    from PIL import Image

    g = Image.open(tmp_path / "v.gif")
    assert g.size == (100, 60)  # even size
    total = 0
    for i in range(g.n_frames):  # Pillow merges repeated frames: count their time instead
        g.seek(i)
        total += g.info["duration"]
    assert total == pytest.approx(700, abs=1)  # 0 .. 0.6 s at 10 fps (the GIF cap) = 7 frames


def test_encoder_without_frames_fails(tmp_path):
    (tmp_path / "frames.txt").write_text("", encoding="utf-8")
    r = subprocess.run(
        [sys.executable, "-m", "app.encode_video", str(tmp_path), str(tmp_path / "v.mp4")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert r.returncode != 0 and "no frames" in r.stderr


@pytest.mark.gui
def test_screenshot_and_recording(qtbot, monkeypatch, tmp_path):
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        cap = w.capture
        shot = cap.screenshot(tmp_path / "view.png")
        assert shot is not None and shot.stat().st_size > 1000
        assert not QGuiApplication.clipboard().image().isNull()
        assert cap.screenshot(tmp_path / "win.png", whole=True) is not None
        assert w.record_action.isCheckable()
        assert cap.start() and cap.recording and cap.badge.isVisibleTo(w)
        qtbot.wait(700)
        out = cap.stop(tmp_path / "rec.mp4", gif=True)
        assert out is not None and out.stat().st_size > 0
        assert (tmp_path / "rec.gif").is_file()
        assert not cap.recording and not cap.badge.isVisibleTo(w)
        assert cap.stop() is None  # not recording
    finally:
        w.undo_stack.setClean()
        w.close()
