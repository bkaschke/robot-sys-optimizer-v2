"""Size handles of a stay-out / speed zone in the view (GitHub #16): a small cube on each face
(``doc.zones.face_handles``); dragging one moves that face along its outward direction. Like
``app.gizmo``, the owner decides what a drag does: ``on_drag(face, amount)`` gets the move (m)
since the press and places the handles again with ``set_handles``. Kept a constant size on screen.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pyvista as pv
import vtk

COLOR = "#f5f5f5"
HOVER = "#f5d90a"


class SizeHandles:
    def __init__(
        self,
        plotter,
        on_drag: Callable[[str, float], None],
        on_start: Callable[[str], None] | None = None,
        on_end: Callable[[], None] | None = None,
        size: float = 0.018,
    ):
        """``size``: a cube's edge as a fraction of the view height."""
        self.p = plotter
        self.on_drag, self.on_start, self.on_end = on_drag, on_start, on_end
        self.size = size
        self.visible = False
        self.handles: list[tuple[str, np.ndarray, np.ndarray, object]] = []  # face, point, dir, actor
        self._picker = vtk.vtkPropPicker()
        self._picker.PickFromListOn()
        self._hot = None
        self._drag = None  # (face, point, dir, start value)
        iren = plotter.iren.interactor
        self._iren = iren
        self._tags = [
            iren.AddObserver("LeftButtonPressEvent", self._press, 11.0),
            iren.AddObserver("MouseMoveEvent", self._move, 11.0),
            iren.AddObserver("LeftButtonReleaseEvent", self._release, 11.0),
        ]
        self._ren_tag = plotter.renderer.AddObserver("StartEvent", lambda *_: self._place())

    # --- state -----------------------------------------------------------------------------

    def set_handles(self, faces) -> None:
        """``faces``: (face, world point, world outward direction); [] hides them all."""
        names = [f for f, _p, _d in faces]
        if names != [h[0] for h in self.handles]:
            self._clear()
            for f, pt, d in faces:
                a = self.p.add_mesh(pv.Cube(), color=COLOR, pickable=True, reset_camera=False, lighting=False)
                self._picker.AddPickList(a)
                self.handles.append((f, np.asarray(pt, float), np.asarray(d, float), a))
        else:
            self.handles = [
                (f, np.asarray(pt, float), np.asarray(d, float), h[3])
                for (f, pt, d), h in zip(faces, self.handles, strict=True)
            ]
        self.visible = bool(faces)
        self._place()

    def _clear(self) -> None:
        for *_x, a in self.handles:
            self.p.remove_actor(a, render=False)
        self._picker.InitializePickList()
        self.handles = []
        self._hot = None

    def _scale(self, at) -> float:
        cam = self.p.renderer.GetActiveCamera()
        if cam.GetParallelProjection():
            h = 2 * cam.GetParallelScale()
        else:
            d = np.linalg.norm(np.asarray(cam.GetPosition()) - at)
            h = 2 * d * np.tan(np.radians(cam.GetViewAngle()) / 2)
        return max(h * self.size, 1e-4)

    def _place(self) -> None:
        for _f, pt, d, a in self.handles:
            M = np.eye(4)
            z = d / np.linalg.norm(d)
            ref = np.array([0, 0, 1.0]) if abs(z[2]) < 0.9 else np.array([1.0, 0, 0])
            x = np.cross(ref, z)
            x /= np.linalg.norm(x)
            M[:3, :3] = np.column_stack([x, np.cross(z, x), z]) * self._scale(pt)
            M[:3, 3] = pt
            a.user_matrix = M
            a.SetVisibility(self.visible)

    def remove(self) -> None:
        for t in self._tags:
            self._iren.RemoveObserver(t)
        self.p.renderer.RemoveObserver(self._ren_tag)
        self._clear()

    # --- mouse -------------------------------------------------------------------------------

    def _ray(self, x: int, y: int):
        ren = self.p.renderer
        pts = []
        for z in (0.0, 1.0):
            ren.SetDisplayPoint(x, y, z)
            ren.DisplayToWorld()
            w = np.asarray(ren.GetWorldPoint(), float)
            pts.append(w[:3] / w[3])
        d = pts[1] - pts[0]
        return pts[0], d / np.linalg.norm(d)

    @staticmethod
    def _along(o, a, p, d) -> float | None:
        """Position along the line o + t a closest to the ray p + s d."""
        b = a @ d
        den = 1 - b * b
        if den < 1e-6:
            return None
        w = o - p
        return float((b * (d @ w) - (a @ w)) / den)

    def _pick(self, x: int, y: int):
        if not self.visible or not self._picker.Pick(x, y, 0, self.p.renderer):
            return None
        hit = self._picker.GetViewProp()
        return next((h for h in self.handles if h[3] is hit), None)

    def _highlight(self, h) -> None:
        if h is self._hot:
            return
        if self._hot is not None:
            self._hot[3].prop.color = COLOR
        if h is not None:
            h[3].prop.color = HOVER
        self._hot = h
        self.p.render()

    def _abort(self, k: int) -> None:
        self._iren.GetCommand(self._tags[k]).SetAbortFlag(1)

    def _press(self, obj, _e) -> None:
        if obj.GetControlKey():
            return
        h = self._pick(*obj.GetEventPosition())
        if h is None:
            return
        f, pt, d, _a = h
        a = d / np.linalg.norm(d)
        v0 = self._along(pt, a, *self._ray(*obj.GetEventPosition()))
        if v0 is None:
            return
        self._highlight(h)
        self._drag = (f, pt.copy(), a, v0)
        if self.on_start:
            self.on_start(f)
        self._abort(0)

    def _move(self, obj, _e) -> None:
        x, y = obj.GetEventPosition()
        if self._drag is None:
            if self.visible:
                self._highlight(self._pick(x, y))
            return
        f, pt, a, v0 = self._drag
        v = self._along(pt, a, *self._ray(x, y))
        if v is not None:
            self.on_drag(f, v - v0)
        self._abort(1)

    def _release(self, _obj, _e) -> None:
        if self._drag is None:
            return
        self._drag = None
        if self.on_end:
            self.on_end()
        self._abort(2)
