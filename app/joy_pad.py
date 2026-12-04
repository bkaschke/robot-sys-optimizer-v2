"""A joystick pad for driving a mobile base (GitHub #4): drag the dot away from the centre to drive
(the further, the faster); let go and it springs back and the base stops."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

SIZE_PX = 120
DOT_PX = 18


class JoyPad(QWidget):
    moved = Signal(float, float)  # x (right), y (forward), each -1..1

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(SIZE_PX, SIZE_PX)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setToolTip("Drag the dot to drive: up = forward; the further, the faster. Let go to stop.")
        self.vx = self.vy = 0.0

    def active(self) -> bool:
        return abs(self.vx) > 1e-6 or abs(self.vy) > 1e-6

    def set_vector(self, x: float, y: float) -> None:
        r = math.hypot(x, y)
        if r > 1.0:
            x, y = x / r, y / r
        self.vx, self.vy = float(x), float(y)
        self.moved.emit(self.vx, self.vy)
        self.update()

    def _from_mouse(self, p) -> None:
        r = (SIZE_PX - DOT_PX) / 2
        c = SIZE_PX / 2
        self.set_vector((p.x() - c) / r, (c - p.y()) / r)

    def mousePressEvent(self, e) -> None:  # noqa: N802 - Qt override
        if e.button() == Qt.MouseButton.LeftButton:
            self._from_mouse(e.position())

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if e.buttons() & Qt.MouseButton.LeftButton:
            self._from_mouse(e.position())

    def mouseReleaseEvent(self, _e) -> None:  # noqa: N802
        self.set_vector(0.0, 0.0)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = SIZE_PX / 2
        p.setPen(QPen(QColor("#6b7280"), 1.5))
        p.setBrush(QColor("#1f2329"))
        p.drawEllipse(QPointF(c, c), c - 2, c - 2)
        p.setPen(QPen(QColor("#4b5563"), 1))
        p.drawLine(QPointF(c, 6), QPointF(c, SIZE_PX - 6))
        p.drawLine(QPointF(6, c), QPointF(SIZE_PX - 6, c))
        r = (SIZE_PX - DOT_PX) / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#4f9cf0"))
        p.drawEllipse(QPointF(c + self.vx * r, c - self.vy * r), DOT_PX / 2, DOT_PX / 2)
        p.end()
