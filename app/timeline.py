"""Playback timeline (review round 2026-12-02): the cycle as a strip under the play slider, one
coloured band per stop, a tick at every sample with an issue (red) or a planned configuration
change (yellow). Click to jump there."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from doc.colors import PALETTE

MARK = {"reconfigure": "#ffd60a"}  # else red
ISSUE_RED = "#ff1a1a"


class Timeline(QWidget):
    jump = Signal(float)  # a time (s) clicked

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(14)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(
            "The cycle by stop (colours as on the part); red: an issue, yellow: a configuration change."
        )
        self.segments: list[tuple[float, float, int, str]] = []  # (t0, t1, stop, colour)
        self.marks: list[tuple[float, str]] = []  # (t, colour)
        self.t0 = self.t1 = 0.0

    def set_data(self, times=None, samples=None, colors=None) -> None:
        """``colors``: one per stop (None: the plan palette)."""
        self.segments, self.marks = [], []
        if not times or not samples:
            self.update()
            return
        n = min(len(times), len(samples))
        T = [float(t) for t in times[:n]]
        self.t0, self.t1 = T[0], T[-1]
        pal = list(colors) if colors else []

        def col(stop: int) -> str:
            return pal[stop] if 0 <= stop < len(pal) else PALETTE[stop % len(PALETTE)]

        start = 0
        for i in range(1, n + 1):
            if i == n or samples[i].station != samples[start].station:
                end = T[i] if i < n else T[-1]
                st = samples[start].station
                self.segments.append((T[start], end, st, col(st)))
                start = i
        self.marks = [(T[i], MARK.get(samples[i].issue, ISSUE_RED)) for i in range(n) if samples[i].issue]
        self.update()

    def _x(self, t: float) -> float:
        span = max(self.t1 - self.t0, 1e-9)
        return (t - self.t0) / span * self.width()

    def click_at(self, frac: float) -> None:
        """Jump to ``frac`` (0..1) of the cycle."""
        if self.segments:
            self.jump.emit(self.t0 + float(np.clip(frac, 0, 1)) * (self.t1 - self.t0))

    def mousePressEvent(self, e) -> None:  # noqa: N802 - Qt
        self.click_at(e.position().x() / max(1, self.width()))

    def paintEvent(self, _e) -> None:  # noqa: N802 - Qt
        p = QPainter(self)
        h = self.height()
        for a, b, _s, c in self.segments:
            p.fillRect(QRectF(self._x(a), 3, max(1.0, self._x(b) - self._x(a)), h - 6), QColor(c))
        for t, c in self.marks:
            p.fillRect(QRectF(self._x(t) - 1, 0, 2, h), QColor(c))
        p.end()
