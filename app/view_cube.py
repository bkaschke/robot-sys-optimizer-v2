"""A Fusion-360-like view cube (user, 2026-12-02) in place of VTK's camera orientation widget, which
jumped about under the mouse.

The cube sits in the view's top-right corner in its own small viewport and turns with the camera.
GitHub #2: it used to be a second renderer *layer* with a see-through highlight, which drew
triangle wedges on an older AMD card; now it is a renderer on the main layer that keeps the main
image's colours and clears only the depth in its corner, and the highlight is solid. ``simple``
(Graphics ▸ Simple view cube) turns the hover highlight off: moving the mouse never redraws.
Hovering lights up the face, edge or corner under the mouse; clicking it turns the view to look at
the part from that side (faces: Top, Front, Right, ...; edges and corners: the views between
them). Dragging the cube orbits the view about the point looked at (review round 2026-12-02).
The zoom and the point looked at stay. Clicks on the cube never reach the orbit or pick tools.
"""

from __future__ import annotations

import numpy as np
import pyvista as pv
import vtk

SIZE_PX = 140  # the cube's square in the corner
MARGIN_PX = 8
EDGE = 0.18  # of the half size: the band along edges / corners that picks them
DRAG_PX = 4  # a press that moves further than this is a drag (orbit), not a click (snap)
DEG_PER_PX = 0.5  # orbit speed of a drag
FACE_COLOR = "#dfe3e8"
TEXT_COLOR = "#33373d"
HOVER_COLOR = "#4f9cf0"
LABELS = {  # outward normal -> face text (world z up; Front looks along +y)
    (0, 0, 1): "TOP",
    (0, 0, -1): "BOTTOM",
    (0, -1, 0): "FRONT",
    (0, 1, 0): "BACK",
    (1, 0, 0): "RIGHT",
    (-1, 0, 0): "LEFT",
}


def _region_box(n: tuple[int, int, int]) -> pv.PolyData:
    """The highlight for a face / edge / corner ``n`` (components -1, 0, 1)."""
    lo, hi = [], []
    for c in n:
        if c == 0:
            lo.append(-0.5 + EDGE)
            hi.append(0.5 - EDGE)
        else:
            a, b = (0.5 - EDGE, 0.505) if c > 0 else (-0.505, -0.5 + EDGE)
            lo.append(a)
            hi.append(b)
    return pv.Box(bounds=(lo[0], hi[0], lo[1], hi[1], lo[2], hi[2]))


class ViewCube:
    def __init__(self, plotter, on_turn=None):
        self.plotter = plotter
        self.on_turn = on_turn  # called with the view direction after a click (optional)
        rw = plotter.ren_win
        ren = vtk.vtkRenderer()
        ren.SetLayer(0)  # no second layer (GitHub #2)
        ren.PreserveColorBufferOn()  # draw over the scene: no background square
        ren.PreserveDepthBufferOff()  # but in front of it
        ren.InteractiveOff()
        ren.SetUseDepthPeeling(False)
        rw.AddRenderer(ren)
        self.ren = ren
        self._build()
        self.simple = False  # no hover highlight (Graphics ▸ Simple view cube)
        self.hover: tuple | None = None
        self.dragging = False
        self._press_at: tuple[int, int] | None = None  # display point of a press on the cube
        self._last: tuple[int, int] | None = None
        self._moved = False
        self.picker = vtk.vtkCellPicker()
        self.picker.SetTolerance(0.0005)
        self.picker.PickFromListOn()
        self.picker.AddPickList(self.body)
        plotter.renderer.AddObserver("StartEvent", lambda *_: self.sync())
        iren = plotter.iren.interactor
        self._iren = iren
        self._tags = {
            "LeftButtonPressEvent": iren.AddObserver("LeftButtonPressEvent", self._press, 10.0),
            "MouseMoveEvent": iren.AddObserver("MouseMoveEvent", self._move, 10.0),
            "LeftButtonReleaseEvent": iren.AddObserver("LeftButtonReleaseEvent", self._release, 10.0),
        }

    # --- drawing ----------------------------------------------------------------------------

    def _actor(self, mesh, color, opacity=1.0, lighting=True):
        m = vtk.vtkPolyDataMapper()
        m.SetInputData(mesh)
        a = vtk.vtkActor()
        a.SetMapper(m)
        p = a.GetProperty()
        p.SetColor(pv.Color(color).float_rgb)
        p.SetOpacity(opacity)
        p.SetLighting(lighting)
        self.ren.AddActor(a)
        return a

    def _build(self) -> None:
        self.body = self._actor(pv.Cube(), FACE_COLOR)
        self.body.GetProperty().SetAmbient(0.55)
        self.body.GetProperty().SetDiffuse(0.5)
        edges = pv.Cube().extract_feature_edges(80)
        e = self._actor(edges, "#8a929c", lighting=False)
        e.GetProperty().SetLineWidth(1.5)
        e.PickableOff()
        for n, text in LABELS.items():
            t = pv.Text3D(text, depth=0.0)
            t.points -= np.array(t.center)
            s = min(0.5 / max(t.bounds[1] - t.bounds[0], 1e-6), 0.2 / max(t.bounds[3] - t.bounds[2], 1e-6))
            t.scale(s, inplace=True)
            # text lies in its xy plane facing +z: turn it onto the face, upright on side faces
            nz = np.array(n, float)
            up = np.array([0, 1.0, 0]) if abs(nz[2]) > 0.5 else np.array([0, 0, 1.0])
            if nz[2] < -0.5:
                up = np.array([0, -1.0, 0])
            x = np.cross(up, nz)
            M = np.eye(4)
            M[:3, :3] = np.column_stack([x, up, nz])
            M[:3, 3] = nz * 0.506
            t.transform(M, inplace=True)
            a = self._actor(t, TEXT_COLOR, lighting=False)
            a.PickableOff()
        self.hi = self._actor(_region_box((0, 0, 1)), HOVER_COLOR, lighting=False)  # solid (#2)
        self.hi.PickableOff()
        self.hi.VisibilityOff()

    def sync(self) -> None:
        """Square corner viewport; the cube's camera looks the way the main camera does."""
        w, h = self.plotter.ren_win.GetSize()
        if w <= 0 or h <= 0:
            return
        s = min(SIZE_PX, w // 3, h // 3)
        x0 = (w - s - MARGIN_PX) / w
        y0 = (h - s - MARGIN_PX) / h
        self.ren.SetViewport(max(0.0, x0), max(0.0, y0), (w - MARGIN_PX) / w, (h - MARGIN_PX) / h)
        main = self.plotter.renderer.GetActiveCamera()
        d = np.subtract(main.GetFocalPoint(), main.GetPosition())
        n = np.linalg.norm(d)
        if n < 1e-12:
            return
        cam = self.ren.GetActiveCamera()
        cam.SetFocalPoint(0, 0, 0)
        cam.SetPosition(*(-d / n * 3.2))
        cam.SetViewUp(*main.GetViewUp())
        cam.ParallelProjectionOn()
        cam.SetParallelScale(0.9)
        self.ren.ResetCameraClippingRange()

    # --- picking ----------------------------------------------------------------------------

    def inside(self, x: int, y: int) -> bool:
        w, h = self.plotter.ren_win.GetSize()
        vx0, vy0, vx1, vy1 = self.ren.GetViewport()
        return vx0 * w <= x <= vx1 * w and vy0 * h <= y <= vy1 * h

    def direction_at(self, x: int, y: int) -> tuple[int, int, int] | None:
        """The face / edge / corner under display point (x, y) as its outward direction."""
        self.sync()
        if not self.inside(x, y) or not self.picker.Pick(x, y, 0, self.ren):
            return None
        p = np.array(self.picker.GetPickPosition(), float)
        return tuple(int(np.sign(c)) if abs(c) > 0.5 - EDGE else 0 for c in p)

    def click(self, n) -> None:
        """Look at the scene from side ``n`` (keeps the point looked at and the distance)."""
        n = np.asarray(n, float)
        if not np.any(n):
            return
        n /= np.linalg.norm(n)
        cam = self.plotter.camera
        fp = np.asarray(cam.focal_point, float)
        dist = max(cam.distance, 1e-3)
        up = (0.0, 1.0, 0.0) if abs(n[2]) > 0.999 else (0.0, 0.0, 1.0)
        cam.position = tuple(fp + n * dist)
        cam.up = up
        self.plotter.renderer.ResetCameraClippingRange()
        if self.on_turn is not None:
            self.on_turn(-n)
        self.plotter.render()

    def _abort(self, event: str) -> None:
        self._iren.GetCommand(self._tags[event]).SetAbortFlag(1)

    def _press(self, obj, _e) -> None:
        x, y = obj.GetEventPosition()
        if not self.inside(x, y):
            return
        self._abort("LeftButtonPressEvent")
        self._press_at = self._last = (x, y)  # a click on release, or a drag if it moves
        self._moved = False
        self.dragging = True

    def _release(self, obj, _e) -> None:
        if not self.dragging:
            return
        self._abort("LeftButtonReleaseEvent")
        self.dragging = False
        at, self._press_at = self._press_at, None
        if not self._moved and at is not None:
            n = self.direction_at(*at)
            if n is not None:
                self.click(n)

    def set_simple(self, on: bool) -> None:
        self.simple = bool(on)
        if self.simple and self.hover is not None:
            self.hover = None
            self.hi.VisibilityOff()

    def orbit(self, dx: float, dy: float) -> None:
        """Turn the view about the point looked at: ``dx`` px about the vertical, ``dy`` px up /
        down (the cube turns with it)."""
        cam = self.plotter.renderer.GetActiveCamera()
        cam.Azimuth(-dx * DEG_PER_PX)
        cam.Elevation(-dy * DEG_PER_PX)
        cam.OrthogonalizeViewUp()
        self.plotter.renderer.ResetCameraClippingRange()
        self.plotter.render()

    def _move(self, obj, _e) -> None:
        x, y = obj.GetEventPosition()
        if self.dragging:
            self._abort("MouseMoveEvent")
            px, py = self._press_at
            if not self._moved and max(abs(x - px), abs(y - py)) <= DRAG_PX:
                return
            self._moved = True
            lx, ly = self._last
            self._last = (x, y)
            self.orbit(x - lx, y - ly)
            return
        if self.simple:
            return
        n = self.direction_at(x, y) if self.inside(x, y) else None
        if n == self.hover:
            return
        self.hover = n
        if n is None:
            self.hi.VisibilityOff()
        else:
            self.hi.GetMapper().SetInputData(_region_box(n))
            self.hi.VisibilityOn()
        self.plotter.render()
