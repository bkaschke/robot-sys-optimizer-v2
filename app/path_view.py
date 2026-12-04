"""Path preview (design phase 3): each group's visit order as a tube a few mm off the surface, a green
start ball, a red end ball, and thin links between groups (from the v1 Qt prototype's TargetView)."""

from __future__ import annotations

import numpy as np
import pyvista as pv

from app.meshes import PATH_COLOR

OFFSET_M = 0.003  # drawn off the surface along the normals, not hidden in it


class PathView:
    def __init__(self, viewport):
        self.view = viewport
        self.actors: list = []
        self.visible = True  # model tree "Paths" (GitHub #7)

    def set_visible(self, on: bool) -> None:
        self.visible = bool(on)
        for a in self.actors:
            a.SetVisibility(self.visible)
        self.view.plotter.render()

    def clear(self) -> None:
        for a in self.actors:
            self.view.plotter.remove_actor(a, render=False)
        self.actors = []

    def _add(self, mesh, T, **kw) -> None:
        a = self.view.plotter.add_mesh(mesh, pickable=False, reset_camera=False, render=False, **kw)
        a.user_matrix = T
        a.SetVisibility(self.visible)
        self.actors.append(a)

    def show(self, runs: list[np.ndarray], scale: float) -> None:
        """``runs``: per group, points in visit order (part frame, already offset); ``scale``: the
        part's size (m), for tube and ball sizes."""
        self.clear()
        T = self.view.doc.T_world_part() if self.view.doc is not None else np.eye(4)
        r = max(0.0015, 0.0012 * scale)
        prev_end = None
        for run in runs:
            if len(run) == 0:
                continue
            if len(run) > 1:
                self._add(pv.lines_from_points(run).tube(radius=r, n_sides=8), T, color=PATH_COLOR)
            self._add(pv.Sphere(radius=3 * r, center=run[0]), T, color="#30a46c")
            self._add(pv.Sphere(radius=3 * r, center=run[-1]), T, color="#e5484d")
            if prev_end is not None:
                self._add(pv.Line(prev_end, run[0]), T, color="#8b8d98", line_width=1)
            prev_end = run[-1]
        self.view.plotter.render()
