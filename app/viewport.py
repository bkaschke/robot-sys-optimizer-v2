"""The 3D view (design 6.4): the document's part, robot, tool, external axis, targets and stay-out
zones in a pyvistaqt ``QtInteractor``. Drawing code adapted from the v1 Qt prototype
(``proto/qt_viewer/scene.py``), reading the v2 ``Document`` instead of v1's Session.

Items are redrawn one at a time (``refresh(item)``); moving the part only changes actor matrices.
"""

from __future__ import annotations

import numpy as np
import pinocchio as pin
import pyvista as pv
from PySide6.QtWidgets import QVBoxLayout, QWidget
from pyvistaqt import QtInteractor

from app.graphics import PRESETS, GraphicsSettings
from app.meshes import (
    CARRIER_COLOR,
    COLLISION_COLOR,
    PART_COLOR,
    ROBOT_COLOR,
    SELECT_COLOR,
    STAYOUT_COLOR,
    TARGET_COLOR,
    TOOL_COLOR,
    load_visual,
    to_pv,
)

DRAWN = ("part", "robot", "tool", "axis", "targets", "stayouts")
LOD_FACES = 150_000  # parts above this are drawn decimated while the view moves
VIEWS = {  # name -> (direction the camera looks along, view up)
    "top": ((0, 0, -1), (0, 1, 0)),
    "front": ((0, 1, 0), (0, 0, 1)),
    "right": ((-1, 0, 0), (0, 0, 1)),
    "iso": ((-1, 1, -1), (0, 0, 1)),
}


class Viewport(QWidget):
    q = None  # jogged joints (rad); None: the robot's home
    axis_v: dict | None = None  # jogged external axis values; None: where the base is saved
    target_colors: dict | None = None  # point id -> colour (a shown plan's stations)
    base_T: np.ndarray | None = None  # base pose of a played path sample (overrides the axis)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.plotter = QtInteractor(self)
        from app.legend import ViewLegend

        self.legend = ViewLegend(self.plotter)  # colour key (the window fills it)
        lay.addWidget(self.plotter.interactor)
        self.doc = None
        self.actors: dict[str, list] = {k: [] for k in DRAWN}
        self.isolated = False  # the project's items hidden (Builder workspace)
        self.target_scale = 1.0  # target marker size factor (View > Graphics > Settings)
        self.frame_actors: dict[str, list] = {}  # coordinate frames shown: name -> 3 arrow actors
        self.footprint_actor = None  # the tool's footprint at the TCP (Paths > Process map)
        self._T_world_flange = None
        self._edges_actor = None  # feature edges of the part (graphics settings)
        self.visible: dict[str, bool] = dict.fromkeys(DRAWN, True)
        self.graphics: GraphicsSettings = PRESETS["Balanced"]
        self._part_full = self._part_lod = None
        p = self.plotter
        self._floor_color = "#9aa6b4"
        p.set_background("#f4f6f8", top="#c9d3df")
        from app.view_cube import ViewCube

        self.cube = ViewCube(p)  # Fusion-like: click a face / edge / corner to look from there
        gs = getattr(self, "graphics", None)
        if gs is not None:
            self.cube.set_simple(gs.simple_cube)
        self._floor = None
        iren = p.iren.interactor
        iren.AddObserver("StartInteractionEvent", lambda *_: self._lod(True))
        iren.AddObserver("EndInteractionEvent", lambda *_: self._lod(False))
        # right-click menu (user, 2026-12-03): a right-click opens it, a right-drag still zooms
        self.on_context = None  # callback(x, y) in VTK display coordinates
        self._rpress = None
        iren.AddObserver(
            "RightButtonPressEvent", lambda o, _e: self._right(*o.GetEventPosition(), press=True), 20.0
        )
        iren.AddObserver(
            "RightButtonReleaseEvent", lambda o, _e: self._right(*o.GetEventPosition(), press=False), 20.0
        )

    CLICK_SLOP_PX = 4

    def _right(self, x: int, y: int, press: bool) -> None:
        if press:
            self._rpress = (x, y)
            return
        p0, self._rpress = self._rpress, None
        if p0 is None or abs(x - p0[0]) + abs(y - p0[1]) > self.CLICK_SLOP_PX or self.on_context is None:
            return
        self.on_context(x, y)

    def item_at(self, x: int, y: int) -> str | None:
        """The model item drawn at display point (x, y): "part", "targets", "robot", "tool",
        "axis", "stayouts/<i>", "stops" (a stop marker or ghost); None: empty space."""
        cands = [(a, k) for k in ("part", "targets", "robot", "tool", "axis") for a in self.actors[k]]
        cov = getattr(self, "_cov_actor", None)
        if cov is not None:
            cands.append((cov, "part"))
        ids = getattr(self, "_zone_ids", [])
        cands += [(a, f"stayouts/{i}") for a, i in zip(self.actors["stayouts"], ids, strict=False)]
        cands += [(a, "stops") for kind in ("markers", "ghosts") for a in self.stop_actors(kind)]
        cands = [(a, k) for a, k in cands if a.GetVisibility()]
        if not cands:
            return None
        import vtk

        picker = vtk.vtkPropPicker()
        picker.PickFromListOn()
        was = []
        for a, _k in cands:
            picker.AddPickList(a)
            was.append(a.GetPickable())
            a.SetPickable(True)
        try:
            hit = picker.GetViewProp() if picker.Pick(x, y, 0, self.plotter.renderer) else None
        finally:
            for (a, _k), p in zip(cands, was, strict=True):
                a.SetPickable(p)
        return next((k for a, k in cands if a is hit), None)

    # --- document -------------------------------------------------------------------------

    def set_document(self, doc) -> None:
        self.doc = doc
        self.q = self.axis_v = self.target_colors = self.base_T = None  # view state of one document
        self._clear_frames()
        for k in DRAWN:
            self._draw(k)
        self.apply_view_state()
        self._draw_floor()
        self.view("iso")

    def set_colors(self, bottom: str, top: str, floor: str) -> None:
        """Background gradient and floor grid colour (light / dark mode)."""
        self.plotter.set_background(bottom, top=top)
        self._floor_color = floor
        if self._floor is not None:
            self._floor.GetProperty().SetColor(*(int(floor[i : i + 2], 16) / 255 for i in (1, 3, 5)))
        self.plotter.render()

    def scene_bounds(self) -> tuple[float, ...] | None:
        """(xmin, xmax, ymin, ymax, zmin, zmax) of the drawn items (not the floor), or None."""
        b = [a.GetBounds() for k in DRAWN for a in self.actors[k] if a.GetVisibility()]
        if not b:
            return None
        B = np.array(b, float)
        return (B[:, 0].min(), B[:, 1].max(), B[:, 2].min(), B[:, 3].max(), B[:, 4].min(), B[:, 5].max())

    def _draw_floor(self) -> None:
        """A floor grid at z = 0 a little larger than the cell, in 0.5 m / 1 m squares."""
        if self._floor is not None:
            self.plotter.remove_actor(self._floor, render=False)
            self._floor = None
        b = self.scene_bounds()
        if b is None:
            return
        cx, cy = (b[0] + b[1]) / 2, (b[2] + b[3]) / 2
        size = float(np.ceil(max(b[1] - b[0], b[3] - b[2], 2.0) * 1.4))
        cell = 0.5 if size <= 12 else 1.0
        n = max(int(size / cell), 1)
        plane = pv.Plane(
            center=(cx, cy, 0.0), i_size=n * cell, j_size=n * cell, i_resolution=n, j_resolution=n
        )
        self._floor = self.plotter.add_mesh(
            plane, style="wireframe", color=self._floor_color, opacity=0.4, pickable=False, reset_camera=False
        )

    def refresh(self, item: str) -> None:
        """Redraw what depends on ``item`` (a document item id)."""
        if self.doc is None:
            return
        if item == "part":
            T = self.doc.T_world_part()
            for a in self.actors["part"] + self.actors["targets"]:
                a.user_matrix = T
            if getattr(self, "_psel_actor", None) is not None:  # picked targets (GitHub #3)
                self._psel_actor.user_matrix = T
            if self.band_actor is not None:  # the mobile standoff band follows the part (#5)
                self._draw("axis")
            if self.doc.project.part is None or self._part_mesh_changed():
                self._draw("part")
                self._draw("targets")
        elif item in ("robot", "tool", "axis"):
            if item == "axis":
                self.axis_v = None
            for k in ("robot", "tool", "axis"):
                self._draw(k)
        elif item in DRAWN:
            self._draw(item)
        elif item == "view":
            self.apply_view_state()
        self._pose_frames()
        self._sync_coverage()
        self.plotter.render()

    def _sync_coverage(self) -> None:
        """The coverage layer stands in for the part: its visibility and pose, the part hidden."""
        a = getattr(self, "_cov_actor", None)
        if a is None or self.doc is None:
            return
        a.SetVisibility(self.visible["part"] and not self.isolated)
        a.user_matrix = np.asarray(self.doc.T_world_part(), float)
        if self.part_actor is not None:
            self.part_actor.SetVisibility(False)

    def set_visible(self, item: str, on: bool) -> None:
        self.visible[item] = on
        for a in self.actors.get(item, []):
            a.SetVisibility(on and not self.isolated)
        self._sync_coverage()
        self.plotter.render()

    def set_isolated(self, on: bool) -> None:
        """Hide the project's items (the Builder shows only the package it makes)."""
        self.isolated = on
        for k in DRAWN:
            for a in self.actors[k]:
                a.SetVisibility(self.visible[k] and not on)
        self._sync_coverage()
        self.plotter.render()

    # --- drawing --------------------------------------------------------------------------

    def _clear(self, key: str) -> None:
        for a in self.actors[key]:
            self.plotter.remove_actor(a, render=False)
        self.actors[key] = []

    def _add(self, key: str, mesh, T=None, **kw):
        kw.setdefault("smooth_shading", True)
        a = self.plotter.add_mesh(mesh, reset_camera=False, render=False, **kw)
        if T is not None:
            a.user_matrix = np.asarray(T, float)
        a.SetVisibility(self.visible[key] and not self.isolated)
        self.actors[key].append(a)
        return a

    def _part_mesh_changed(self) -> bool:
        part = self.doc.project.part
        return getattr(self, "_part_src", None) != (part.mesh, part.units, part.scale)

    # --- selection on the part ------------------------------------------------------------

    @property
    def part_actor(self):
        return getattr(self, "_part_actor", None)

    def show_selection(self, faces) -> None:
        """Highlight the part's triangles ``faces`` (the pick tools' selection)."""
        pd = self._part_full
        if pd is None:
            return
        sel = np.zeros(pd.n_cells)
        faces = np.asarray(list(faces), int)
        if len(faces):
            sel[faces] = 1.0
        pd.cell_data["sel"] = sel
        pd.Modified()
        self.plotter.render()

    def selection_count(self) -> int:
        pd = self._part_full
        return 0 if pd is None else int(np.count_nonzero(pd.cell_data["sel"]))

    def _draw(self, key: str) -> None:
        self._clear(key)
        if key == "axis":
            self._remove_band()
        doc = self.doc
        if doc is None:
            return
        getattr(self, f"_draw_{key}")(doc)
        self._apply_opacity(key)
        self._pose_frames()  # the part frame follows a moved part

    # --- view settings per item (opacity, coordinate frames) ------------------------------------

    def _view_state(self):
        doc = self.doc
        try:
            return doc.get("view") if doc is not None else None
        except KeyError:
            return None

    def _apply_opacity(self, key: str) -> None:
        """The item's opacity factor (model tree > Opacity) on top of each actor's own opacity."""
        st = self._view_state()
        f = 1.0 if st is None else float(st.opacity.get(key, 1.0))
        for a in self.actors.get(key, []):
            base = getattr(a, "_rso_opacity", None)
            if base is None:
                base = a.GetProperty().GetOpacity()
                a._rso_opacity = base
            a.GetProperty().SetOpacity(base * f)

    def apply_view_state(self) -> None:
        """Opacity and coordinate frames from the document's view settings."""
        for k in DRAWN:
            self._apply_opacity(k)
        self._clear_frames()
        st = self._view_state()
        if st is not None:
            for name, size in st.frames.items():
                self._add_frame(name, float(size))
        self._pose_frames()
        self.plotter.render()

    def _clear_frames(self) -> None:
        for acts in self.frame_actors.values():
            for a in acts:
                self.plotter.remove_actor(a, render=False)
        self.frame_actors = {}

    def _add_frame(self, name: str, size: float) -> None:
        acts = []
        for axis, color in ((0, "#ff3b30"), (1, "#34c759"), (2, "#0a84ff")):
            d = np.zeros(3)
            d[axis] = 1.0
            arrow = pv.Arrow(start=(0, 0, 0), direction=d, scale=size, tip_length=0.18, shaft_radius=0.025)
            acts.append(
                self.plotter.add_mesh(arrow, color=color, reset_camera=False, render=False, pickable=False)
            )
        self.frame_actors[name] = acts

    def frame_pose(self, name: str):
        """World pose of coordinate frame ``name`` (world, part, robot base, tool TCP), or None."""
        doc = self.doc
        if doc is None:
            return None
        if name == "world":
            return np.eye(4)
        if name == "part":
            return np.asarray(doc.T_world_part(), float) if doc.project.part is not None else None
        if name == "robot":
            return np.asarray(self.T_base(), float) if doc.robot_model() is not None else None
        if name == "flange":
            return self._T_world_flange
        if name == "tool":
            if self._T_world_flange is None:
                return None
            tm = doc.tool_model()
            T_ft = tm.T_flange_tcp(tm.ee.tcps[0].name) if tm is not None and tm.ee.tcps else np.eye(4)
            return self._T_world_flange @ T_ft
        return None

    def paint_part(self, mesh, rgb) -> None:
        """Face colours ``rgb`` on the part ``mesh`` (part frame), changed in place when the same
        mesh is painted again (playback paints every tick)."""
        pd = getattr(self, "_cov_pd", None)
        if pd is not None and getattr(self, "_cov_src", None) is mesh and pd.n_cells == len(rgb):
            pd.cell_data["rgb"][:] = np.asarray(rgb, np.uint8)
            pd.Modified()
            self.plotter.render()
            return
        self.show_coverage(mesh, rgb)
        self._cov_src = mesh

    def set_footprint(self, mesh) -> None:
        """Draw ``mesh`` (pyvista, TCP frame) at the tool's TCP; None removes it."""
        if self.footprint_actor is not None:
            self.plotter.remove_actor(self.footprint_actor, render=False)
            self.footprint_actor = None
        if mesh is not None:
            a = self.plotter.add_mesh(
                mesh, color="#ffb000", opacity=0.35, reset_camera=False, render=False, pickable=False
            )
            a.GetProperty().SetEdgeVisibility(False)
            self.footprint_actor = a
        self._pose_frames()
        self.plotter.render()

    def _pose_frames(self) -> None:
        fa = getattr(self, "footprint_actor", None)
        if fa is not None:
            T = self.frame_pose("tool")
            fa.SetVisibility(T is not None)
            if T is not None:
                fa.user_matrix = T
        for name, acts in self.frame_actors.items():
            T = self.frame_pose(name)
            for a in acts:
                a.SetVisibility(T is not None)
                if T is not None:
                    a.user_matrix = T

    @property
    def point_selection_actor(self):
        return getattr(self, "_psel_actor", None)

    def show_point_selection(self, ids) -> None:
        """The picked targets (GitHub #3) drawn as yellow dots over their markers; empty: none."""
        old = getattr(self, "_psel_actor", None)
        if old is not None:
            self.plotter.remove_actor(old, render=False)
            self._psel_actor = None
        doc = self.doc
        ids = set(ids or ())
        if ids and doc is not None:
            P = np.array([p.p for p in doc.get("targets").points if p.id in ids], float).reshape(-1, 3)
            if len(P):
                self._psel_actor = self.plotter.add_points(
                    P,  # part frame: follows the part (refresh)
                    color="#ffd400",
                    point_size=12,
                    render_points_as_spheres=True,
                    pickable=False,
                    reset_camera=False,
                    render=False,
                )
                self._psel_actor.user_matrix = np.asarray(doc.T_world_part(), float)
        self.plotter.render()

    @property
    def highlight_actor(self):
        return getattr(self, "_hl_actor", None)

    def show_highlight(self, P_world=None) -> None:
        """A ring around one target point (the Results dock's selection); None: none."""
        old = getattr(self, "_hl_actor", None)
        if old is not None:
            self.plotter.remove_actor(old, render=False)
            self._hl_actor = None
        if P_world is not None and self.doc is not None:
            r = 2.5 * getattr(self, "target_size_m", 0.02)
            s = pv.Sphere(radius=r, center=np.asarray(P_world, float), theta_resolution=24, phi_resolution=16)
            self._hl_actor = self.plotter.add_mesh(
                s, color="#ffd60a", opacity=0.45, reset_camera=False, render=False, pickable=False
            )
        self.plotter.render()

    def show_coverage(self, mesh, rgb=None) -> None:
        """Paint the part by coverage (``mesh``: part frame, ``rgb``: (n_faces, 3) uint8) in place
        of the plain part; None: back to the plain part."""
        old = getattr(self, "_cov_actor", None)
        if old is not None:
            self.plotter.remove_actor(old, render=False)
        self._cov_actor = self._cov_src = self._cov_pd = None
        part = self.part_actor
        if mesh is not None and self.doc is not None and part is not None:
            pd = to_pv(mesh)
            pd.cell_data["rgb"] = np.asarray(rgb, np.uint8)
            self._cov_pd = pd
            a = self.plotter.add_mesh(
                pd,
                scalars="rgb",
                rgb=True,
                reset_camera=False,
                render=False,
                smooth_shading=False,
                pickable=False,
                specular=0.35,
                specular_power=20,
                show_scalar_bar=False,
            )
            a.user_matrix = np.asarray(self.doc.T_world_part(), float)
            a.SetVisibility(self.visible["part"] and not self.isolated)  # part may be hidden by us
            part.SetVisibility(False)
            self._cov_actor = a
        elif part is not None:
            part.SetVisibility(self.visible["part"] and not self.isolated)
        self.plotter.render()

    @property
    def floor_map_actor(self):
        return getattr(self, "_floor_map", None)

    def show_floor_map(self, xs=None, ys=None, rgba=None, best=None) -> None:
        """A coloured floor grid (base placement scores): cell colours ``rgba`` (ny, nx, 4) on the
        grid xs x ys (m) just above the floor, the best position marked; None clears."""
        import pyvista as pv

        for name in ("_floor_map", "_floor_best"):
            old = getattr(self, name, None)
            if old is not None:
                self.plotter.remove_actor(old, render=False)
            setattr(self, name, None)
        if rgba is not None and len(xs) > 1 and len(ys) > 1:
            dx, dy = float(xs[1] - xs[0]), float(ys[1] - ys[0])
            grid = pv.ImageData(
                dimensions=(len(xs) + 1, len(ys) + 1, 1),
                spacing=(dx, dy, 1.0),
                origin=(float(xs[0]) - dx / 2, float(ys[0]) - dy / 2, 0.003),
            )
            grid.cell_data["rgba"] = np.asarray(rgba, np.uint8).reshape(-1, 4)
            self._floor_map = self.plotter.add_mesh(
                grid,
                scalars="rgba",
                rgba=True,
                reset_camera=False,
                render=False,
                pickable=False,
                lighting=False,
                show_scalar_bar=False,
            )
            if best is not None:
                m = pv.Cylinder(
                    center=(best[0], best[1], 0.01), direction=(0, 0, 1), radius=0.08, height=0.01
                )
                self._floor_best = self.plotter.add_mesh(
                    m, color="#1565c0", reset_camera=False, render=False, pickable=False
                )
        self.plotter.render()

    def stop_actors(self, kind: str) -> list:
        """Actors of the shown stops: ``kind`` "markers" or "ghosts"."""
        return list(getattr(self, "_stop_actors", {}).get(kind, []))

    def show_stops(self, poses=(), colors=(), markers: bool = True, ghosts: bool = False) -> None:
        """A numbered floor disc (``markers``) and a see-through robot, tool and carriage
        (``ghosts``) at every stop; ``poses``: doc.ghosts.StopPose list, () clears."""
        for lst in getattr(self, "_stop_actors", {}).values():
            for a in lst:
                self.plotter.remove_actor(a, render=False)
        self._stop_actors = {"markers": [], "ghosts": []}
        doc = self.doc
        if doc is None or not poses:
            self.plotter.render()
            return
        if markers:
            for p in poses:
                c = colors[p.index] if p.index < len(colors) else "#888888"
                x, y = (float(v) for v in p.T_world_base[:2, 3])
                disc = pv.Disc(center=(x, y, 0.003), inner=0.0, outer=0.18, c_res=48)
                a = self.plotter.add_mesh(
                    disc, color=c, opacity=0.85, reset_camera=False, render=False, pickable=False
                )
                lab = self.plotter.add_point_labels(
                    np.array([[x, y, 0.02]]),
                    [str(p.index + 1)],
                    font_size=18,
                    text_color="white",
                    shape_color=c,
                    shape_opacity=0.9,
                    always_visible=True,
                    show_points=False,
                    render=False,
                )
                self._stop_actors["markers"] += [a, lab]
        if ghosts:
            self._stop_actors["ghosts"] = self._ghosts(doc, poses, colors)
        self.plotter.render()

    def _ghosts(self, doc, poses, colors) -> list:
        geo = getattr(self, "_robot_geo", None)
        out = []
        try:
            car = doc.carrier()
        except Exception:  # noqa: BLE001
            car = None

        def add(mesh, T, c):
            a = self.plotter.add_mesh(
                mesh, color=c, opacity=0.22, reset_camera=False, render=False, pickable=False
            )
            a.user_matrix = np.asarray(T, float)
            out.append(a)

        for p in poses:
            c = colors[p.index] if p.index < len(colors) else ROBOT_COLOR
            if car is not None and car.kind != "static" and p.carrier:
                v = car.clip({k: p.carrier[k] for k in car.dofs if k in p.carrier})
                if len(v) == len(car.dofs):
                    for b in car.moving_bodies(v):
                        add(to_pv(b.mesh), b.T, c)
            if geo is None or p.q is None:
                continue
            r, gm, gd, data, T_univ_base, links = geo
            q = np.asarray(p.q, float)
            pin.forwardKinematics(r.model, data, q)
            pin.updateGeometryPlacements(r.model, data, gm, gd)
            T_world_univ = p.T_world_base @ np.linalg.inv(T_univ_base)
            for gid, a in links:
                add(a.mapper.dataset, T_world_univ @ np.asarray(gd.oMg[gid].homogeneous), c)
            T_world_flange = p.T_world_base @ r.fk(q)
            for a, T_flange_link in getattr(self, "_tool_links", []):
                add(a.mapper.dataset, T_world_flange @ T_flange_link, c)
        if geo is not None:
            self._pose_robot()  # the shared pinocchio data back to the drawn robot
        return out

    @property
    def coverage_actor(self):
        return getattr(self, "_cov_actor", None)

    def _draw_part(self, doc) -> None:
        if getattr(self, "_cov_actor", None) is not None:  # a new part: the old coverage is stale
            self.plotter.remove_actor(self._cov_actor, render=False)
            self._cov_actor = None
        self._part_full = self._part_lod = self._part_actor = None
        part = doc.project.part
        self._part_src = None if part is None else (part.mesh, part.units, part.scale)
        if part is None:
            return
        pd = to_pv(doc.part_mesh())
        pd.cell_data["sel"] = np.zeros(pd.n_cells)  # 1 = selected (pick tools)
        self._part_full = pd
        if pd.n_cells > LOD_FACES:
            self._part_lod = pd.decimate(1 - LOD_FACES / pd.n_cells / 4)
        a = self._add(
            "part",
            pd,
            doc.T_world_part(),
            scalars="sel",
            cmap=[PART_COLOR, SELECT_COLOR],
            clim=(0, 1),
            show_scalar_bar=False,
            smooth_shading=False,
            pickable=True,
            specular=0.35,
            specular_power=20,
        )
        self._part_actor = a
        self._apply_edges()

    # --- pose state (jog: view state, not saved) ------------------------------------------

    def joints(self):
        """Joints drawn (rad): the jogged ones, else the robot's home."""
        doc = self.doc
        r = doc.robot_model() if doc is not None else None
        if r is None:
            return None
        if self.q is not None and len(self.q) == r.nq:
            return np.asarray(self.q, float)
        return doc.home_q()

    def T_base(self) -> np.ndarray:
        """Robot base pose drawn: on the carriage at the jogged axis values, else the saved one."""
        doc = self.doc
        if self.base_T is not None:
            return self.base_T
        if self.axis_v is not None:
            try:
                c = doc.carrier()
            except Exception:  # noqa: BLE001
                c = None
            if c is not None and c.kind != "static":
                from doc.mobile_jog import free_clip

                return c.T_world_base(free_clip(c, self.axis_v))  # a mobile base: no x / y limits
        return doc.T_world_base()

    def set_joints(self, q) -> None:
        self.base_T = None  # jogging ends a played path pose
        self.q = None if q is None else np.asarray(q, float)
        self._pose_robot()
        self.plotter.render()

    def show_sample(self, q, carrier: dict | None, T_world_base) -> None:
        """A path sample (playback): joints, carrier values and base pose; all None: back to the
        saved cell."""
        self.base_T = None if T_world_base is None else np.asarray(T_world_base, float)
        if q is not None or T_world_base is None:
            self.q = None if q is None else np.asarray(q, float)
        self.axis_v = None if carrier is None else dict(carrier)
        self._pose_axis()
        self._pose_robot()
        self.plotter.render()

    def _pose_axis(self) -> None:
        """Move the drawn carrier bodies to the current axis values (playback, jog): the actors
        are kept and only their matrices change; rebuilt only when the bodies differ."""
        doc = self.doc
        bodies = None if doc is None else self._axis_bodies(doc)
        acts = self.actors["axis"]
        key = None if bodies is None else [(b.name, len(b.mesh.vertices)) for b in bodies]
        if not bodies or key != getattr(self, "_axis_key", None) or len(acts) != len(bodies):
            self._draw("axis")
            return
        for a, b in zip(acts, bodies, strict=True):
            a.user_matrix = np.asarray(b.T, float)

    def _axis_bodies(self, doc):
        """The carrier's bodies (world poses) for the current axis values; None: no axis."""
        try:
            c = doc.carrier()
        except Exception:  # noqa: BLE001 - a broken axis setup is shown as no axis, not a crash
            return None
        if c.kind == "static":  # a pedestal / riser: carriage bodies under the fixed robot base
            T = c.T_world_carriage({})
            return c._bodies("carriage", T) + c._bodies("lift", T)
        from doc.mobile_jog import free_clip

        v = free_clip(c, self.axis_v if self.axis_v is not None else c.values_for_base(doc.T_world_base()))
        return c.moving_bodies(v) + c.static_bodies()  # a mobile base: no x / y limits (GitHub #4)

    def set_axis(self, values: dict | None) -> None:
        self.base_T = None  # jogging the axis ends a played path pose
        self.axis_v = None if values is None else dict(values)
        self._draw("axis")
        self._pose_robot()
        self.plotter.render()

    def _pose_robot(self) -> None:
        """Move the drawn robot links and tool to the current joints and base (no reload)."""
        geo = getattr(self, "_robot_geo", None)
        doc = self.doc
        if geo is None or doc is None:
            return
        r, gm, gd, data, T_univ_base, links = geo
        q = self.joints()
        pin.forwardKinematics(r.model, data, np.asarray(q, float))
        pin.updateGeometryPlacements(r.model, data, gm, gd)
        T_world_univ = self.T_base() @ np.linalg.inv(T_univ_base)
        for gid, a in links:
            a.user_matrix = T_world_univ @ np.asarray(gd.oMg[gid].homogeneous)
        T_world_flange = self.T_base() @ r.fk(q)
        for a, T_flange_link in getattr(self, "_tool_links", []):
            a.user_matrix = T_world_flange @ T_flange_link
        self._T_world_flange = T_world_flange
        self._pose_preview()  # a tool design shown (GitHub #8) moves with the flange
        self._pose_frames()  # the base and TCP frames follow the robot

    def _draw_robot(self, doc) -> None:
        self._robot_geo = None
        r = doc.robot_model()
        if r is None:
            return
        urdf = str(r.spec.folder / r.spec.urdf)
        gm = pin.buildGeomFromUrdf(r.model, urdf, pin.GeometryType.VISUAL, None, [str(r.spec.folder)])
        gd = pin.GeometryData(gm)
        data = r.model.createData()
        pin.framesForwardKinematics(r.model, data, pin.neutral(r.model))
        T_univ_base = np.asarray(data.oMf[r.base_frame_id].homogeneous)
        links = []
        for gid, go in enumerate(gm.geometryObjects):
            m = load_visual(getattr(go, "meshPath", ""), go.meshScale)
            if m is not None:
                a = self._add(
                    "robot", to_pv(m), np.eye(4), color=ROBOT_COLOR, specular=0.35, specular_power=20
                )
                links.append((gid, a))
        self._robot_geo = (r, gm, gd, data, T_univ_base, links)
        self._pose_robot()

    def set_collision(self, joints=None, tool: bool = False, carrier: bool = False) -> None:
        """Draw in red the robot links moved by ``joints`` (pinocchio joint ids), the tool and / or
        the carriage; no arguments: their own colours again."""
        joints = set(joints or ())
        on = bool(joints or tool or carrier)
        if not on and not getattr(self, "_collision_on", False):
            return  # nothing red: no recolour, no extra redraw (playback frames)
        self._collision_on = on
        geo = getattr(self, "_robot_geo", None)
        if geo is not None:
            gm, links = geo[1], geo[5]
            for gid, a in links:
                hot = gm.geometryObjects[gid].parentJoint in joints
                a.GetProperty().SetColor(pv.Color(COLLISION_COLOR if hot else ROBOT_COLOR).float_rgb)
        for a, _T in getattr(self, "_tool_links", []):
            a.GetProperty().SetColor(pv.Color(COLLISION_COLOR if tool else TOOL_COLOR).float_rgb)
        for a in self.actors["axis"]:
            a.GetProperty().SetColor(pv.Color(COLLISION_COLOR if carrier else CARRIER_COLOR).float_rgb)
        self.plotter.render()

    def _draw_tool(self, doc) -> None:
        self._tool_links = []
        tm, r = doc.tool_model(), doc.robot_model()
        if tm is None or r is None:
            return
        T_fh = tm.T_flange_head()
        for hl in tm.links:
            a = self._add(
                "tool", to_pv(hl.mesh), np.eye(4), color=TOOL_COLOR, specular=0.35, specular_power=20
            )
            self._tool_links.append((a, T_fh @ hl.T_head_link))
        # the connector tube from the flange mount to the head (GitHub #8); see-through when it is
        # not collision geometry
        self._connector_actor = None
        m = tm.extension_mesh()
        if m is not None:
            ext = tm.ee.extension
            a = self._add(
                "tool",
                to_pv(m),
                np.eye(4),
                color=TOOL_COLOR,
                opacity=1.0 if ext.collision else 0.45,
                specular=0.35,
                specular_power=20,
            )
            self._tool_links.append((a, np.eye(4)))
            self._connector_actor = a
        self._pose_robot()
        if self.preview_actor is not None:
            self._pose_preview()

    @property
    def connector_actor(self):
        return getattr(self, "_connector_actor", None)

    @property
    def preview_actor(self):
        return getattr(self, "_preview_actor", None)

    def preview_connector(self, values) -> None:
        """Show a connector shape (a tool optimizer design) see-through over the tool; None: hide."""
        old = self.preview_actor
        if old is not None:
            self.plotter.remove_actor(old, render=False)
        self._preview_actor = None
        tm = self.doc.tool_model() if self.doc is not None and values is not None else None
        m = tm.extension_mesh(values) if tm is not None else None
        if m is not None:
            self._preview_actor = self.plotter.add_mesh(
                to_pv(m), color="#3ec7e0", opacity=0.55, pickable=False, reset_camera=False
            )
            self._pose_preview()
        self.plotter.render()

    def _pose_preview(self) -> None:
        T = getattr(self, "_T_world_flange", None)
        if self.preview_actor is not None and T is not None:
            self.preview_actor.user_matrix = np.asarray(T, float)

    def _draw_axis(self, doc) -> None:
        bodies = self._axis_bodies(doc) or []
        self._axis_key = [(b.name, len(b.mesh.vertices)) for b in bodies]
        for b in bodies:
            self._add("axis", to_pv(b.mesh), b.T, color=CARRIER_COLOR, opacity=0.9, pickable=False)
        self._draw_band(doc)

    @property
    def band_actor(self):
        return getattr(self, "_band_actor", None)

    def _draw_band(self, doc) -> None:
        """The floor band a mobile base's facing side may stand in (GitHub #5), green."""
        from doc.mobile_side import band_quads

        try:
            quads = band_quads(doc)
        except Exception:  # noqa: BLE001 - no part mesh yet: no band
            quads = []
        self._remove_band()
        if not quads:
            return
        pts = np.vstack([q for q, _s in quads])
        faces = np.hstack([[4, 4 * i, 4 * i + 1, 4 * i + 2, 4 * i + 3] for i in range(len(quads))])
        # its own actor, not one of the carrier's bodies: playback moves those in place and
        # colours them red in a collision
        self._band_actor = self.plotter.add_mesh(
            pv.PolyData(pts, faces=faces),
            color="#30a46c",
            opacity=0.35,
            pickable=False,
            reset_camera=False,
            render=False,
        )

    def _remove_band(self) -> None:
        a = getattr(self, "_band_actor", None)
        if a is not None:
            self.plotter.remove_actor(a, render=False)
        self._band_actor = None

    def _draw_targets(self, doc) -> None:
        pts = doc.get("targets").points
        if not pts:
            return
        P = np.array([p.p for p in pts], float)
        N = np.array([p.n for p in pts], float)
        size = 0.02
        if doc.project.part is not None:
            size = max(0.01, 0.012 * float(np.linalg.norm(doc.part_mesh().extents)))
        size *= self.target_scale
        self.target_size_m = size  # the drawn marker size (m)
        colors = self.target_colors
        if not colors:
            cones = self._cones(P, N, size)
            self._add("targets", cones, doc.T_world_part(), color=TARGET_COLOR, pickable=False)
            return
        ids = np.array([p.id for p in pts])
        col = np.array([colors.get(int(i), TARGET_COLOR) for i in ids])
        for c in dict.fromkeys(col.tolist()):  # one actor per colour (a plan's stops)
            m = col == c
            self._add("targets", self._cones(P[m], N[m], size), doc.T_world_part(), color=c, pickable=False)

    def set_target_scale(self, scale: float) -> None:
        """Target markers ``scale`` times their default size (the default follows the part's size)."""
        self.target_scale = float(scale)
        self._draw("targets")
        self.plotter.render()

    def set_target_colors(self, colors: dict[int, str] | None) -> None:
        """Colour targets by point id (a plan's stations); None: the plain target colour."""
        self.target_colors = dict(colors) if colors else None
        self._draw("targets")
        self.plotter.render()

    @staticmethod
    def _cones(P, N, size):
        pd = pv.PolyData(P)
        pd["n"] = N
        return pd.glyph(
            orient="n",
            scale=False,
            factor=size,
            geom=pv.Arrow(tip_length=0.35, tip_radius=0.12, shaft_radius=0.04),
        )

    def _draw_stayouts(self, doc) -> None:
        from core.stayout import obstacles

        try:
            obs = obstacles(doc.get("stayouts"), doc.resolve)
        except Exception:  # noqa: BLE001
            return
        zs = doc.get("stayouts")
        # the zone index of each drawn actor (stay-outs first, then speed zones): right-click
        self._zone_ids = [i for i, p in enumerate(zs) if p.speed_pct is None] + [
            i for i, p in enumerate(zs) if p.speed_pct is not None
        ]
        for o in obs:
            self._add("stayouts", to_pv(o.mesh), o.T, color=STAYOUT_COLOR, opacity=0.25, pickable=False)
        from core.speed_zones import speed_zones

        self._speed = []
        try:
            zones = speed_zones(doc.get("stayouts"), doc.resolve)
        except Exception:  # noqa: BLE001
            zones = []
        for z in zones:
            a = self._add(
                "stayouts", to_pv(z.mesh()), np.eye(4), color="#f5c400", opacity=0.18, pickable=False
            )
            self._speed.append(a)

    def speed_zone_actors(self) -> list:
        return list(getattr(self, "_speed", []))

    def envelope_actors(self) -> list:
        return list(getattr(self, "_envelope", []))

    def show_envelope(self, spheres=()) -> None:
        """See-through reach spheres ((centre, radius) per stop); () clears."""
        import pyvista as pv

        for a in getattr(self, "_envelope", []):
            self.plotter.remove_actor(a, render=False)
        self._envelope = []
        for c, r in spheres:
            m = pv.Sphere(
                radius=float(r), center=tuple(np.asarray(c, float)), theta_resolution=40, phi_resolution=24
            )
            self._envelope.append(
                self.plotter.add_mesh(
                    m, color="#faaa28", opacity=0.1, reset_camera=False, render=False, pickable=False
                )
            )
        self.plotter.render()

    # --- view -----------------------------------------------------------------------------

    def view(self, name: str) -> None:
        p = self.plotter
        if name != "fit":
            d, up = VIEWS[name]
            d = np.asarray(d, float) / np.linalg.norm(d)
            cam = p.camera
            fp = np.asarray(cam.focal_point, float)
            dist = max(cam.distance, 1.0)
            cam.position = tuple(fp - d * dist)
            cam.up = up
        b = self.scene_bounds()
        p.reset_camera(render=False, bounds=b) if b is not None else p.reset_camera(render=False)
        p.render()

    def apply_graphics(self, gs: GraphicsSettings) -> None:
        self.graphics = gs
        p = self.plotter
        p.disable_anti_aliasing()
        if gs.aa != "none":
            p.enable_anti_aliasing(gs.aa)
        (p.enable_ssao if gs.ssao else p.disable_ssao)()
        (p.enable_shadows if gs.shadows else p.disable_shadows)()
        (p.enable_depth_peeling if gs.transparency else p.disable_depth_peeling)()
        if getattr(self, "cube", None) is not None:
            self.cube.set_simple(gs.simple_cube)
        self._apply_edges()
        p.render()

    def measure_fps(self, frames: int = 10) -> float:
        """Frames per second of full redraws of the current scene, the camera turning a little."""
        import time

        p = self.plotter
        cam = p.camera
        p.render()
        t0 = time.perf_counter()
        for _ in range(frames):
            cam.Azimuth(1.0)
            p.render()
        dt = time.perf_counter() - t0
        cam.Azimuth(-float(frames))
        p.render()
        return frames / dt if dt > 0 else float("inf")

    def _apply_edges(self) -> None:
        """CAD-style feature edges (creases over 30 deg and open boundaries) as lines over the part,
        not every triangle edge; moved with the part, shown per the graphics settings."""
        old = getattr(self, "_edges_actor", None)
        if old is not None:
            self.plotter.remove_actor(old, render=False)
            if old in self.actors["part"]:
                self.actors["part"].remove(old)
            self._edges_actor = None
        pd = self._part_full
        # VTK's shadow pass cannot draw lines (shader error 'vertexVC' undeclared): no edges then
        if pd is None or not self.graphics.edges or self.graphics.shadows:
            return
        if getattr(self, "_edges_of", None) is not pd:
            self._edges_pd = pd.extract_feature_edges(
                feature_angle=30,
                boundary_edges=True,
                feature_edges=True,
                manifold_edges=False,
                non_manifold_edges=False,
            )
            self._edges_of = pd
        if self._edges_pd.n_cells == 0:
            return
        self._edges_actor = self._add(
            "part",
            self._edges_pd,
            self.doc.T_world_part(),
            color="#3a4452",
            line_width=1.5,
            pickable=False,
            lighting=False,
            smooth_shading=False,
        )

    def _lod(self, moving: bool) -> None:
        a = getattr(self, "_part_actor", None)
        if a is None or self._part_lod is None or not self.graphics.lod_while_moving:
            return
        a.mapper.SetInputData(self._part_lod if moving else self._part_full)
        a.mapper.SetScalarVisibility(not moving)  # the decimated copy has no selection colours

    def close(self) -> bool:
        self.plotter.close()
        return super().close()
