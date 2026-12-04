"""Mouse tools on the part (v2 design 6.5 / 7.1), ported from the v1 Qt prototype
(``proto/qt_viewer/surface_tools.py``, itself modelled on the user's Path Optimizer):

- **Orbit**: normal viewing;
- **Face**: click a CAD face (STEP parts) to add it to the selection, click again to remove it; on a
  mesh part it fills the smooth region (like *Fill +*);
- **Brush + / −**: left-drag paints / erases the triangles within the brush radius (a ring shows the
  brush; triangles turned more than 90 deg away are left alone: not the back of a thin part);
- **Fill + / −**: click to add / remove the connected smooth region (edges up to the fill angle);
- **Add point / Delete points**: put one target on the surface / delete the targets near the cursor;
- **Select points / Brush points** (GitHub #3): pick *targets*, not the surface: click one (Ctrl+click
  adds or removes), drag a loop around some (lasso), or paint over them; only targets facing the
  camera are taken. Delete (key or the Targets panel button) deletes the picked ones.

While a tool is on, the middle button orbits (left is the tool), right-drag and the wheel zoom.
Selections are triangle ids of the part mesh in the part frame. Selecting is view state (no undo);
what is made from a selection (a target group) is an undoable command.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pyvista as pv
import vtk

from core.mesh_select import grow_region
from core.surface_grid import FacePainter
from doc.target_select import front_facing, in_polygon, nearest, within

MODES = (
    "Orbit",
    "Face",
    "Brush +",
    "Brush −",
    "Fill +",
    "Fill −",
    "Add point",
    "Delete points",
    "Select points",
    "Brush points",
)
BRUSH_MODES = ("Brush +", "Brush −", "Delete points")
POINT_MODES = ("Select points", "Brush points")
CLICK_PX = 10  # a click takes the nearest target within this many pixels
BRUSH_PX = 25  # Brush points: the brush radius on the screen
LASSO_MIN_PX = 4  # a press that moves less than this is a click, not a lasso
HINTS = {
    "Orbit": "Left-drag rotates, middle-drag pans, wheel zooms.",
    "Face": "Click a face of the part to select it (again to unselect). Middle-drag rotates.",
    "Brush +": "Drag over the part to paint the selection. Middle-drag rotates.",
    "Brush −": "Drag over the part to erase the selection. Middle-drag rotates.",
    "Fill +": "Click the part to select a smooth region. Middle-drag rotates.",
    "Fill −": "Click the part to unselect a smooth region. Middle-drag rotates.",
    "Add point": "Click the part to add one target there.",
    "Delete points": "Click or drag over targets to delete them.",
    "Select points": "Click a target to select it (Ctrl+click adds / removes); drag a loop around "
    "targets to select them. Delete deletes the selected targets. Middle-drag rotates.",
    "Brush points": "Paint over targets to select them (Ctrl: unselect). Delete deletes them.",
}


class PickTools:
    def __init__(
        self,
        viewport,
        on_point: Callable[[np.ndarray, np.ndarray], None],
        on_delete: Callable[[np.ndarray, float, np.ndarray, int], None],
        say: Callable[[str], None],
    ):
        """``on_point(p, n)``: add a target (part frame); ``on_delete(p, radius, n, stroke)``:
        delete targets near p (part frame; one stroke = one undo step)."""
        self.view = viewport
        self.on_point, self.on_delete, self.say = on_point, on_delete, say
        self.mode = "Orbit"
        self.radius_m = 0.05
        self.fill_deg = 20.0
        self.selected: set[int] = set()
        self.selection_changed: list[Callable[[], None]] = []
        self.points: set[int] = set()  # picked target ids (GitHub #3)
        self.picked: int | None = None  # the target a click just took (its tree row follows)
        self.points_changed: list[Callable[[], None]] = []
        self._lasso: list[tuple[int, int]] = []
        self._lasso_actor = None
        self.stroke = 0
        self._painter = None
        self._painter_of = None
        self._down = self._rotating = False
        self._cp = vtk.vtkCellPicker()
        self._cp.SetTolerance(0.0005)
        self._cp.PickFromListOn()
        p = viewport.plotter
        ring = pv.Circle(radius=1.0, resolution=72)
        self.ring = p.add_mesh(
            ring.extract_feature_edges(boundary_edges=True, feature_edges=False, manifold_edges=False),
            color="#f5d90a",
            line_width=2,
            pickable=False,
            reset_camera=False,
            lighting=False,
        )
        self.ring.SetVisibility(False)
        iren = p.iren.interactor
        self._iren = iren
        self._tags = {
            ev: iren.AddObserver(ev, fn, 5.0)
            for ev, fn in (
                ("LeftButtonPressEvent", self._press),
                ("MouseMoveEvent", self._move),
                ("LeftButtonReleaseEvent", self._release),
                ("MiddleButtonPressEvent", self._mid_press),
                ("MiddleButtonReleaseEvent", self._mid_release),
            )
        }

    # --- state ----------------------------------------------------------------------------

    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(mode)
        self.mode = mode
        self._draw_lasso([])
        if mode not in BRUSH_MODES:
            self.ring.SetVisibility(False)
        self.say(HINTS[mode])
        self.view.plotter.render()

    def document_changed(self) -> None:
        """The part changed (new import, undo): the old selection means nothing any more."""
        self._painter = None
        self.clear()

    def _changed(self) -> None:
        self.view.show_selection(self.selected)
        for fn in self.selection_changed:
            fn()

    def clear(self) -> None:
        self.selected = set()
        self._changed()

    def set_selection(self, faces) -> None:
        self.selected = {int(f) for f in faces}
        self._changed()

    def select_all(self) -> None:
        doc = self.view.doc
        if doc is not None and doc.project.part is not None:
            self.set_selection(range(len(doc.part_mesh().faces)))

    def _mesh(self):
        doc = self.view.doc
        return None if doc is None or doc.project.part is None else doc.part_mesh()

    def painter(self) -> FacePainter:
        m = self._mesh()
        if self._painter is None or self._painter_of is not m:
            self._painter, self._painter_of = FacePainter(m), m
        return self._painter

    # --- actions (part frame) ---------------------------------------------------------------

    def apply_at(self, face: int, p, n, first: bool = True) -> None:
        """What the current mode does at a surface sample: triangle ``face``, point ``p`` and
        normal ``n`` in the part frame. ``first`` is False for drag samples after the press."""
        m = self._mesh()
        if m is None:
            return
        p, n = np.asarray(p, float), np.asarray(n, float)
        mode = self.mode
        if mode == "Face":
            if not first:
                return
            face_of = self.view.doc.part_faces()
            if face_of is None:  # a mesh part has no CAD faces: fill the smooth region instead
                region = set(int(i) for i in grow_region(m, face, self.fill_deg))
            else:
                region = set(np.flatnonzero(face_of == face_of[face]).tolist())
            if region <= self.selected:
                self.selected -= region
            else:
                self.selected |= region
            self.say(f"{len(region)} triangles; {len(self.selected)} selected")
        elif mode in ("Brush +", "Brush −"):
            faces = set(self.painter().brush(p, n, self.radius_m, 90.0).tolist())
            self.selected = self.selected | faces if mode == "Brush +" else self.selected - faces
        elif mode in ("Fill +", "Fill −"):
            if not first:
                return
            region = set(int(i) for i in grow_region(m, face, self.fill_deg))
            self.selected = self.selected | region if mode == "Fill +" else self.selected - region
            self.say(f"fill: {len(region)} triangles ({len(self.selected)} selected)")
        elif mode == "Add point":
            if first:
                from core.targets import surface_normals

                nn = surface_normals(m, p[None], np.array([face]), None, "interpolated")[0]
                self.on_point(p, nn)
            return
        elif mode == "Delete points":
            self.on_delete(p, self.radius_m, n, self.stroke)
            return
        else:
            return
        self._changed()

    # --- target points (GitHub #3) ---------------------------------------------------------

    def projected(self) -> tuple[np.ndarray, np.ndarray]:
        """(display x y of every target, n x 2; True where it faces the camera), targets in the
        document's order."""
        doc = self.view.doc
        pts = doc.get("targets").points if doc is not None else []
        if not pts:
            return np.zeros((0, 2)), np.zeros(0, bool)
        T = doc.T_world_part()
        P = np.array([p.p for p in pts], float) @ T[:3, :3].T + T[:3, 3]
        N = np.array([p.n for p in pts], float) @ T[:3, :3].T
        ren = self.view.plotter.renderer
        cam = ren.GetActiveCamera()
        m = cam.GetCompositeProjectionTransformMatrix(ren.GetTiledAspectRatio(), -1, 1)
        M = np.array([[m.GetElement(i, j) for j in range(4)] for i in range(4)])
        h = np.c_[P, np.ones(len(P))] @ M.T
        w = h[:, 3:4]
        ndc = h[:, :2] / np.where(np.abs(w) < 1e-12, 1e-12, w)
        W, H = self.view.plotter.ren_win.GetSize()
        x0, y0, x1, y1 = ren.GetViewport()
        xy = np.c_[(ndc[:, 0] + 1) / 2 * (x1 - x0) * W + x0 * W, (ndc[:, 1] + 1) / 2 * (y1 - y0) * H + y0 * H]
        return xy, front_facing(P, N, cam.GetPosition()) & (w[:, 0] > 0)

    def _ids(self, mask) -> set[int]:
        pts = self.view.doc.get("targets").points
        return {pts[i].id for i in np.flatnonzero(mask)}

    def set_points(self, ids, picked: int | None = None) -> None:
        self.points = {int(i) for i in ids}
        self.picked = picked
        for fn in self.points_changed:
            fn()
        self.picked = None

    def clear_points(self) -> None:
        self.set_points(set())

    def prune_points(self) -> None:
        """The targets changed (delete, undo, regenerate): forget picked ids that are gone."""
        doc = self.view.doc
        have = {p.id for p in doc.get("targets").points} if doc is not None else set()
        if self.points - have:
            self.set_points(self.points & have)

    def click_points(self, at, ctrl: bool = False) -> int | None:
        xy, front = self.projected()
        i = nearest(xy, at, CLICK_PX, front)
        if i is None:
            if not ctrl:
                self.clear_points()
            return None
        pid = self.view.doc.get("targets").points[i].id
        if ctrl:
            self.set_points(self.points ^ {pid})
        else:
            self.set_points({pid}, picked=pid)
        self.say(f"{len(self.points)} target(s) selected")
        return pid

    def lasso_points(self, poly, ctrl: bool = False) -> None:
        xy, front = self.projected()
        ids = self._ids(in_polygon(xy, poly) & front)
        self.set_points(self.points | ids if ctrl else ids)
        self.say(f"{len(self.points)} target(s) selected")

    def brush_points(self, at, ctrl: bool = False) -> None:
        xy, front = self.projected()
        ids = self._ids(within(xy, at, BRUSH_PX) & front)
        new = self.points - ids if ctrl else self.points | ids
        if new != self.points:
            self.set_points(new)

    def _draw_lasso(self, pts) -> None:
        if self._lasso_actor is None and len(pts) < 2:
            return
        if self._lasso_actor is None:
            mapper = vtk.vtkPolyDataMapper2D()
            a = vtk.vtkActor2D()
            a.SetMapper(mapper)
            a.GetProperty().SetColor(1.0, 0.85, 0.04)
            a.GetProperty().SetLineWidth(1.5)
            self.view.plotter.renderer.AddViewProp(a)
            self._lasso_actor = a
        if len(pts) < 2:
            self._lasso_actor.VisibilityOff()
            return
        loop = list(pts) + [pts[0]]
        poly = pv.lines_from_points(np.c_[np.asarray(loop, float), np.zeros(len(loop))])
        self._lasso_actor.GetMapper().SetInputData(poly)
        self._lasso_actor.VisibilityOn()

    # --- picking ----------------------------------------------------------------------------

    def _pick(self, x: int, y: int):
        """(face, point, normal) in the part frame under the cursor, or None."""
        a = self.view.part_actor
        if a is None:
            return None
        self._cp.InitializePickList()
        self._cp.AddPickList(a)
        if not self._cp.Pick(x, y, 0, self.view.plotter.renderer) or self._cp.GetCellId() < 0:
            return None
        f = int(self._cp.GetCellId())
        T_inv = np.linalg.inv(np.asarray(a.user_matrix, float))
        p = (T_inv @ np.r_[self._cp.GetPickPosition(), 1.0])[:3]
        return f, p, self._mesh().face_normals[f]

    def _show_ring(self, hit) -> None:
        if hit is None or self.mode not in BRUSH_MODES:
            self.ring.SetVisibility(False)
            return
        _f, p, n = hit
        z = n / np.linalg.norm(n)
        x = np.cross(z, [1.0, 0, 0] if abs(z[0]) < 0.9 else [0, 1.0, 0])
        x /= np.linalg.norm(x)
        M = np.eye(4)
        M[:3, :3] = np.column_stack([x, np.cross(z, x), z]) * self.radius_m
        M[:3, 3] = p + z * 0.0005
        self.ring.user_matrix = np.asarray(self.view.part_actor.user_matrix, float) @ M
        self.ring.SetVisibility(True)

    # --- mouse ------------------------------------------------------------------------------

    def _abort(self, event: str) -> None:
        self._iren.GetCommand(self._tags[event]).SetAbortFlag(1)

    def _press(self, obj, _e) -> None:
        if self.mode == "Orbit":
            return
        if self.mode in POINT_MODES:
            self._down = True
            at = obj.GetEventPosition()
            self._lasso = [at]
            if self.mode == "Brush points":
                self.brush_points(at, bool(obj.GetControlKey()))
                self.view.plotter.render()
            self._abort("LeftButtonPressEvent")
            return
        self._down = True
        self.stroke += 1
        hit = self._pick(*obj.GetEventPosition())
        if hit is not None:
            self.apply_at(*hit, first=True)
        self._abort("LeftButtonPressEvent")  # left is the tool: no camera orbit

    def _move(self, obj, _e) -> None:
        if self.mode == "Orbit" or self._rotating:
            return
        if self.mode in POINT_MODES:
            if not self._down:
                return
            at = obj.GetEventPosition()
            if self.mode == "Brush points":
                self.brush_points(at, bool(obj.GetControlKey()))
            else:
                self._lasso.append(at)
                self._draw_lasso(self._lasso)
            self.view.plotter.render()
            self._abort("MouseMoveEvent")
            return
        hit = self._pick(*obj.GetEventPosition())
        self._show_ring(hit)
        if self._down and hit is not None and self.mode in BRUSH_MODES:
            self.apply_at(*hit, first=False)
        self.view.plotter.render()
        if self._down:
            self._abort("MouseMoveEvent")

    def _release(self, obj, _e) -> None:
        if self._down and self.mode == "Select points":
            path = np.asarray(self._lasso, float).reshape(-1, 2)
            ctrl = bool(obj.GetControlKey())
            if len(path) < 3 or np.ptp(path, axis=0).max() < LASSO_MIN_PX:
                self.click_points(path[0] if len(path) else obj.GetEventPosition(), ctrl)
            else:
                self.lasso_points(path, ctrl)
            self._lasso = []
            self._draw_lasso([])
            self.view.plotter.render()
        if self._down:
            self._down = False
            self._abort("LeftButtonReleaseEvent")

    def _mid_press(self, obj, _e) -> None:
        if self.mode == "Orbit":
            return
        style = obj.GetInteractorStyle()
        style.FindPokedRenderer(*obj.GetEventPosition())
        style.StartRotate()
        self._rotating = True
        self._abort("MiddleButtonPressEvent")

    def _mid_release(self, obj, _e) -> None:
        if not self._rotating:
            return
        obj.GetInteractorStyle().EndRotate()
        self._rotating = False
        self._abort("MiddleButtonReleaseEvent")
