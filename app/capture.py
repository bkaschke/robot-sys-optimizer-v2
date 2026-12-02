"""Screenshots and screen recording (phase 15; View menu).

* Screenshot: the 3D view (rendered by VTK at its full size) or the whole window, saved as a PNG
  and copied to the clipboard.
* Recording: the view or the window captured about ``FPS`` times a second into a temporary
  folder, each frame with its time; Stop encodes them into an MP4 (and a GIF if asked) in a
  separate process (app.encode_video) that holds each frame until the next one, so the video
  plays at the speed things happened on screen.

Files go to the project's ``screenshots/`` folder; an example or an unsaved project asks where.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QElapsedTimer, QTimer
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QFileDialog, QLabel

ROOT = Path(__file__).resolve().parents[1]
FPS = 15
MAX_SECONDS = 30 * 60  # a recording stops itself after 30 minutes


def _stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


class Capture:
    def __init__(self, window):
        self.w = window
        self.whole = False  # the whole window instead of the 3D view
        self.gif = False  # also write a GIF when a recording stops
        self.frames: Path | None = None
        self._list: list[str] = []
        self._clock = QElapsedTimer()
        self._timer = QTimer(window)
        self._timer.setInterval(int(1000 / FPS))
        self._timer.timeout.connect(self._grab_frame)
        self.badge = QLabel()
        self.badge.setStyleSheet("color: #e5484d; font-weight: bold; padding: 0 6px;")
        self.badge.setVisible(False)

    # --- images ---------------------------------------------------------------------------------

    def grab(self, whole: bool | None = None) -> QImage:
        """The 3D view (VTK render) or the whole window as it is on screen."""
        whole = self.whole if whole is None else whole
        if whole:
            scr = self.w.screen() or QGuiApplication.primaryScreen()
            pix = scr.grabWindow(self.w.winId()) if scr is not None else None
            if pix is None or pix.isNull():
                pix = self.w.grab()
            return pix.toImage()
        arr = self.w.view.plotter.screenshot(None, return_img=True)
        arr = np.ascontiguousarray(arr[:, :, :3])
        h, w = arr.shape[:2]
        return QImage(arr.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()

    def folder(self, what: str) -> Path | None:
        doc = self.w.doc
        if doc is not None and doc.folder is not None and not self.w.is_example:
            return Path(doc.folder) / "screenshots"
        d = QFileDialog.getExistingDirectory(self.w, f"Folder for the {what}")
        return Path(d) if d else None

    def screenshot(self, path: Path | None = None, whole: bool | None = None) -> Path | None:
        img = self.grab(whole)
        if img.isNull():
            self.w.say("Nothing to capture.")
            return None
        if path is None:
            f = self.folder("screenshot")
            if f is None:
                return None
            path = f / f"screenshot-{_stamp()}.png"
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not img.save(str(path), "PNG"):
            self.w.say(f"Screenshot not saved: cannot write {path}")
            return None
        QGuiApplication.clipboard().setImage(img)
        self.w.say(f"Screenshot saved and copied to the clipboard: {path}")
        return path

    # --- recording ------------------------------------------------------------------------------

    @property
    def recording(self) -> bool:
        return self.frames is not None

    def start(self) -> bool:
        if self.recording:
            return False
        self.frames = Path(tempfile.mkdtemp(prefix="rso2_rec_"))
        self._list = []
        self._clock.start()
        self._grab_frame()
        self._timer.start()
        self.badge.setVisible(True)
        self.w.say("Recording... View ▸ Stop recording (Ctrl+F12) saves the video.")
        return True

    def _grab_frame(self) -> None:
        if self.frames is None:
            return
        t = self._clock.elapsed() / 1000
        if t > MAX_SECONDS:
            self.stop()
            return
        name = f"f{len(self._list):06d}.png"
        img = self.grab()
        if img.isNull() or not img.save(str(self.frames / name), "PNG", 95):
            return
        self._list.append(f"{name} {t:.4f}")
        self.badge.setText(f"● REC {int(t) // 60}:{int(t) % 60:02d}")

    def stop(self, path: Path | None = None, gif: bool | None = None) -> Path | None:
        """End the recording and write the MP4 (``path``; default: the screenshots folder or
        asked). Returns the video, None when cancelled or failed (the frames are removed)."""
        if not self.recording:
            return None
        self._timer.stop()
        self.badge.setVisible(False)
        frames, self.frames = self.frames, None
        try:
            if not self._list:
                self.w.say("Nothing was recorded.")
                return None
            (frames / "frames.txt").write_text("\n".join(self._list) + "\n", encoding="utf-8")
            if path is None:
                f = self.folder("recording")
                if f is None:
                    self.w.say("Recording discarded.")
                    return None
                path = f / f"recording-{_stamp()}.mp4"
            path = Path(path)
            outs = [path] + ([path.with_suffix(".gif")] if (self.gif if gif is None else gif) else [])
            self.w.busy("Saving the video", 0.0)
            try:
                for out in outs:
                    r = subprocess.run(
                        [sys.executable, "-m", "app.encode_video", str(frames), str(out), str(FPS)],
                        cwd=str(ROOT),
                        capture_output=True,
                        text=True,
                        timeout=1800,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # no console flash
                    )
                    if r.returncode != 0 or not out.is_file():
                        err = (r.stderr or r.stdout).strip().splitlines()
                        self.w.say(f"Video not saved: {err[-1] if err else 'encoder failed'}")
                        return None
            finally:
                self.w.idle()
            n = len(self._list)
            self.w.say(f"Video saved ({n} frames): {path}" + (" and a GIF" if len(outs) > 1 else ""))
            return path
        finally:
            shutil.rmtree(frames, ignore_errors=True)
