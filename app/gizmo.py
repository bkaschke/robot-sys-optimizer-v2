"""(From v1's Qt prototype ``proto/qt_viewer/gizmo.py``; used by ``app.mover``.)

A 3D move / turn handle: three arrows (move along an axis) and
three rings (turn about an axis), drawn at a pose and kept a constant size on screen.

Why not pyvista's ``add_affine_transform_widget``: its arrows stay where they were created while
the object moves, its size is fixed when it is made, and it cannot be limited to some axes
(a rail moves along one). Here the owner decides what a drag does: ``on_drag(kind, axis,
amount)`` gets the move (m) or turn (rad) since the press, and places the handle again with
``set_pose`` (so a refused or clamped move keeps the handle on the object).
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pyvista as pv
import vtk

COLORS = ("#e5484d", "#30a46c", "#3e63dd")
HOVER = "#f5d90a"


class Gizmo:
    def __init__(
        self,
        plotter,
        on_drag: Callable[[str, int, float], None],
        on_start: Callable[[], None] | None = None,
        on_end: Callable[[], None] | None = None,
        size: float = 0.18,
    ):
        """``size``: the handle's length as a fraction of the view height."""
        self.p = plotter
        self.on_drag, self.on_start, self.on_end = on_drag, on_start, on_end
        self.size = size
        self.T = np.eye(4)
        self.visible = False
        self.moves = [True, True, True]  # which arrows / rings are shown
        self.turns = [True, True, True]
        self.parts: list[tuple[str, int, object]] = []  # (kind, axis, actor)
        for i in range(3):
            d = np.eye(3)[i]
            arrow = pv.Arrow(
                start=(0, 0, 0), direction=d, tip_length=0.22, tip_radius=0.07, shaft_radius=0.025
            )
            self.parts.append(("move", i, self._add(arrow, COLORS[i])))
        for i in range(3):
            ring = pv.ParametricTorus(ringradius=0.62, crosssectionradius=0.02)  # in the xy plane
            if i == 0:
                ring.rotate_y(90, inplace=True)
            elif i == 1:
                ring.rotate_x(90, inplace=True)
            self.parts.append(("turn", i, self._add(ring, COLORS[i])))
        self._picker = vtk.vtkPropPicker()
        self._picker.PickFromListOn()
        for _, _, a in self.parts:
            self._picker.AddPickList(a)
        self._hot = None  # (kind, axis, actor) under the cursor or being dragged
        self._drag = None  # (kind, axis, start value)
        iren = plotter.iren.interactor
        self._iren = iren
        self._tags = [
            iren.AddObserver("LeftButtonPressEvent", self._press, 10.0),
            iren.AddObserver("MouseMoveEvent", self._move, 10.0),
            iren.AddObserver("LeftButtonReleaseEvent", self._release, 10.0),
        ]
        self._ren_tag = plotter.renderer.AddObserver("StartEvent", lambda *_: self._place())
        self.set_visible(False)

    def _add(self, mesh, color):
        a = self.p.add_mesh(mesh, color=color, pickable=True, reset_camera=False, lighting=False)
        a.GetProperty().SetOpacity(0.95)
        return a

    # --- state -----------------------------------------------------------------------------

    def set_axes(self, moves=(True, True, True), turns=(True, True, True)) -> None:
        self.moves, self.turns = list(moves), list(turns)
        self.set_visible(self.visible)

    def set_visible(self, on: bool) -> None:
        self.visible = on
        for kind, i, a in self.parts:
            a.SetVisibility(bool(on and (self.moves if kind == "move" else self.turns)[i]))

    def set_pose(self, T) -> None:
        self.T = np.asarray(T, float).copy()
        self._place()

    def set_size(self, size: float) -> None:
        self.size = float(size)
        self._place()
        self.p.render()

    def _scale(self) -> float:
        cam = self.p.renderer.GetActiveCamera()
        if cam.GetParallelProjection():
            h = 2 * cam.GetParallelScale()
        else:
            d = np.linalg.norm(np.asarray(cam.GetPosition()) - self.T[:3, 3])
            h = 2 * d * np.tan(np.radians(cam.GetViewAngle()) / 2)
        return max(h * self.size, 1e-4)

    def _place(self) -> None:
        if not self.visible:
            return
        M = self.T.copy()
        M[:3, :3] = M[:3, :3] * self._scale()
        for _, _, a in self.parts:
            a.user_matrix = M

    def remove(self) -> None:
        for t in self._tags:
            self._iren.RemoveObserver(t)
        self.p.renderer.RemoveObserver(self._ren_tag)
        for _, _, a in self.parts:
            self.p.remove_actor(a, render=False)
        self.parts = []

    # --- mouse -------------------------------------------------------------------------------

    def _ray(self, x: int, y: int) -> tuple[np.ndarray, np.ndarray]:
        ren = self.p.renderer
        pts = []
        for z in (0.0, 1.0):
            ren.SetDisplayPoint(x, y, z)
            ren.DisplayToWorld()
            w = np.asarray(ren.GetWorldPoint(), float)
            pts.append(w[:3] / w[3])
        d = pts[1] - pts[0]
        return pts[0], d / np.linalg.norm(d)

    def _value(self, kind: str, i: int, x: int, y: int) -> float | None:
        """Position along axis i (m) or angle about it (rad) under the cursor."""
        o, a = self.T[:3, 3], self.T[:3, i]
        p, d = self._ray(x, y)
        if kind == "move":  # closest point of the axis line to the mouse ray
            b = a @ d
            den = 1 - b * b
            if den < 1e-6:
                return None
            w = o - p
            return float((b * (d @ w) - (a @ w)) / den)
        dn = d @ a  # the ray meets the ring's plane
        if abs(dn) < 1e-6:
            return None
        hit = p + d * ((o - p) @ a) / dn - o
        u = self.T[:3, (i + 1) % 3]
        v = self.T[:3, (i + 2) % 3]
        return float(np.arctan2(hit @ v, hit @ u))

    def _pick(self, x: int, y: int):
        if not self.visible or not self._picker.Pick(x, y, 0, self.p.renderer):
            return None
        hit = self._picker.GetViewProp()
        return next((pt for pt in self.parts if pt[2] is hit), None)

    def _highlight(self, part) -> None:
        if part is self._hot:
            return
        if self._hot is not None:
            self._hot[2].prop.color = COLORS[self._hot[1]]
        if part is not None:
            part[2].prop.color = HOVER
        self._hot = part
        self.p.render()

    def _abort(self, k: int) -> None:
        self._iren.GetCommand(self._tags[k]).SetAbortFlag(1)

    def _press(self, obj, _e) -> None:
        if obj.GetControlKey():  # Ctrl+click is face picking
            return
        part = self._pick(*obj.GetEventPosition())
        if part is None:
            return
        kind, i, _ = part
        v0 = self._value(kind, i, *obj.GetEventPosition())
        if v0 is None:
            return
        self._highlight(part)
        self._drag = (kind, i, v0, self.T.copy())
        if self.on_start:
            self.on_start()
        self._abort(0)  # no camera orbit while dragging the handle

    def _move(self, obj, _e) -> None:
        x, y = obj.GetEventPosition()
        if self._drag is None:
            if self.visible:
                self._highlight(self._pick(x, y))
            return
        kind, i, v0, T0 = self._drag
        T_now = self.T
        self.T = T0  # measure in the axes the drag started with
        v = self._value(kind, i, x, y)
        self.T = T_now
        if v is not None:
            amount = v - v0
            if kind == "turn":
                amount = (amount + np.pi) % (2 * np.pi) - np.pi
            self.on_drag(kind, i, amount)
        self._abort(1)

    def _release(self, _obj, _e) -> None:
        if self._drag is None:
            return
        self._drag = None
        if self.on_end:
            self.on_end()
        self._abort(2)
