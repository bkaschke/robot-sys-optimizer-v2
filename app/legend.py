"""Colour key of the 3D view (review round 2026-12-02): what the colours shown mean, drawn inside the
render window over any view.

GitHub #13 (it was too large): a compact key with small rows, two columns when it is long, under a
title row "Colour key [-]": a click on the title collapses the key to that row ("[+]" opens it).
Right-click the key: Collapse / Open and Move to a corner of the view. The corner and the collapsed
state are saved per user (QSettings)."""

from __future__ import annotations

import math

import numpy as np
import pyvista as pv
import vtk

from app.meshes import TARGET_COLOR
from doc.colors import REASON_COLORS, REASON_LABELS, UNREACHED

MAX_STOPS = 8
CORNERS = ("lower left", "upper left", "upper right", "lower right")
ROW_PX = 16  # one entry
COL_PX = 150  # one column
TITLE_PX = 20
MARGIN_PX = 8
ONE_COLUMN = 6  # more entries than this: two columns
FONT = 11
BG = (0.12, 0.13, 0.15)
KEY_CORNER = "view/legend_corner"
KEY_COLLAPSED = "view/legend_collapsed"


def _hex(rgb) -> str:
    return "#" + "".join(f"{int(c):02x}" for c in rgb)


def entries(window) -> list[tuple[str, str]]:
    """(colour, text) for what the view shows now."""
    plan = getattr(window, "plan", None)
    doc = window.doc
    if doc is None:
        return []
    paths = getattr(window, "paths", None)
    box = getattr(paths, "process_map", None)
    if box is not None and box.on.isChecked() and paths.out is not None:
        return box.legend()  # the part painted by the process map
    sols = doc.get("results") or []
    shown = getattr(plan, "_shown", None)
    if plan is None or not shown or shown[0] >= len(sols):
        return [(TARGET_COLOR, "Target")] if doc.get("targets").points else []
    sol, colors = sols[shown[0]], shown[1]
    out = [(c, f"Stop {i + 1}") for i, c in enumerate(colors[:MAX_STOPS])]
    if len(colors) > MAX_STOPS:
        out.append(("#888888", f"... {len(colors) - MAX_STOPS} more stops"))
    if sol.unreached:
        if window.advanced:
            res = plan.point_results.get(sol.key) or {}
            reasons = sorted({getattr(res.get(int(i)), "reason", "") or "" for i in sol.unreached})
            for r in reasons:
                text = REASON_LABELS.get(r, r or "not assigned")
                out.append((REASON_COLORS.get(r, UNREACHED), f"Not reached: {text}"))
        else:
            out.append((UNREACHED, "Not reached"))
    if plan.show_cov.isChecked():
        what = plan.score_by.currentData() if window.advanced else "stop"
        if what == "stop":
            out.append(("#c8c8c8", "Part grey: not covered"))
        else:
            from doc import heatmap as hm

            label, unit, lo, hi = hm.SCORES[what]
            out += [
                (_hex(hm.colour(0.0)), f"{label}: {lo:g} {unit} or less"),
                (_hex(hm.colour(0.5)), f"{label}: {(lo + hi) / 2:g} {unit}"),
                (_hex(hm.colour(1.0)), f"{label}: {hi:g} {unit} or more"),
                (_hex(hm.UNSCORED), "Not scored"),
            ]
    return out


class ViewLegend:
    """The colour key of ``plotter``; ``set(entries)`` redraws it, ``setVisible`` switches it."""

    def __init__(self, plotter):
        from app.graphics import store

        self.plotter = plotter
        self.ren = plotter.renderer
        self.entries: list[tuple[str, str]] = []
        self.on = True
        s = store()
        corner = str(s.value(KEY_CORNER, CORNERS[0]))
        self.corner = corner if corner in CORNERS else CORNERS[0]
        self.collapsed = str(s.value(KEY_COLLAPSED, "false")).lower() in ("true", "1")
        self.boxes: list = []  # a vtkLegendBoxActor per column
        self.title = vtk.vtkTextActor()
        tp = self.title.GetTextProperty()
        tp.SetFontSize(FONT + 1)
        tp.SetColor(0.92, 0.93, 0.95)
        tp.SetBackgroundColor(*BG)
        tp.SetBackgroundOpacity(0.85)
        tp.BoldOn()
        self.title.VisibilityOff()
        self.ren.AddViewProp(self.title)
        self._title_rect = (0, 0, 0, 0)  # x, y, w, h in display pixels
        self._box_rect = (0, 0, 0, 0)
        self._pressed = False
        self._start = self.ren.AddObserver("StartEvent", lambda *_: self._place())
        self._iren = plotter.iren.interactor
        self._tags = {
            ev: self._iren.AddObserver(ev, fn, 11.0)
            for ev, fn in (
                ("LeftButtonPressEvent", self._press),
                ("LeftButtonReleaseEvent", self._release),
                ("RightButtonPressEvent", self._right),
            )
        }

    # --- what it shows --------------------------------------------------------------------------

    def text(self) -> str:
        return "\n".join(t for _c, t in self.entries)

    def title_text(self) -> str:
        return "Colour key  [+]" if self.collapsed else "Colour key  [-]"

    def isVisible(self) -> bool:  # noqa: N802 - reads like the Qt widgets beside it
        return self.on and bool(self.entries) and bool(self.title.GetVisibility())

    def box_shown(self) -> bool:
        return any(b.GetVisibility() for b in self.boxes)

    def columns(self) -> int:
        return 1 if len(self.entries) <= ONE_COLUMN else 2

    def box_px(self) -> tuple[int, int]:
        rows = math.ceil(len(self.entries) / self.columns()) if self.entries else 0
        return self.columns() * COL_PX, rows * ROW_PX + 6

    def title_center(self) -> tuple[int, int]:
        x, y, w, h = self._title_rect
        return x + w // 2, y + h // 2

    def setVisible(self, on: bool) -> None:  # noqa: N802
        self.on = bool(on)
        self._draw()

    def set(self, entries: list[tuple[str, str]]) -> None:
        if entries == self.entries and bool(self.title.GetVisibility()) == (self.on and bool(entries)):
            return
        self.entries = list(entries)
        self._draw()

    # --- collapse and corner ------------------------------------------------------------------

    def _save(self) -> None:
        from app.graphics import store

        s = store()
        s.setValue(KEY_CORNER, self.corner)
        s.setValue(KEY_COLLAPSED, self.collapsed)
        s.sync()

    def toggle(self) -> None:
        self.collapsed = not self.collapsed
        self._save()
        self._draw()

    def move_to(self, corner: str) -> None:
        if corner not in CORNERS:
            raise ValueError(f"unknown corner {corner!r}")
        self.corner = corner
        self._save()
        self._place()
        self.plotter.render()

    def menu_actions(self, parent) -> list:
        from PySide6.QtGui import QAction

        a = QAction("Open the colour key" if self.collapsed else "Collapse the colour key", parent)
        a.triggered.connect(self.toggle)
        out = [a]
        for c in CORNERS:
            m = QAction(f"Move to {c}", parent)
            m.setCheckable(True)
            m.setChecked(c == self.corner)
            m.triggered.connect(lambda _on=False, c=c: self.move_to(c))
            out.append(m)
        return out

    # --- drawing --------------------------------------------------------------------------------

    @staticmethod
    def _square():
        pts = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], float)
        return pv.PolyData(pts, faces=[4, 0, 1, 2, 3])

    def _draw(self) -> None:
        for b in self.boxes:
            self.ren.RemoveViewProp(b)
        self.boxes = []
        shown = self.on and bool(self.entries)
        self.title.SetInput(self.title_text())
        self.title.SetVisibility(shown)
        if shown:
            cols = self.columns()
            rows = math.ceil(len(self.entries) / cols)
            sq = self._square()
            for k in range(cols):
                part = self.entries[k * rows : (k + 1) * rows]
                if not part:
                    continue
                b = vtk.vtkLegendBoxActor()
                b.SetNumberOfEntries(rows)
                for i, (c, text) in enumerate(part):
                    b.SetEntry(i, sq, text, pv.Color(c).float_rgb)
                for i in range(len(part), rows):  # an empty row keeps the columns level
                    b.SetEntry(i, sq, " ", BG)
                b.UseBackgroundOn()
                b.SetBackgroundColor(*BG)
                b.SetBackgroundOpacity(0.85)
                b.BorderOff()
                b.SetPadding(2)
                b.GetEntryTextProperty().SetFontSize(FONT)
                b.GetEntryTextProperty().SetColor(0.92, 0.93, 0.95)
                b.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
                b.GetPosition2Coordinate().SetCoordinateSystemToNormalizedViewport()
                b.SetVisibility(not self.collapsed)
                b.PickableOff()
                self.ren.AddViewProp(b)
                self.boxes.append(b)
        self._place()
        if getattr(self.plotter, "ren_win", None) is not None:
            self.plotter.render()

    def _place(self) -> None:
        """Put the title and the columns in the chosen corner (window size may have changed)."""
        rw = getattr(self.plotter, "ren_win", None)
        if rw is None:  # the view is closing
            return
        w, h = rw.GetSize()
        if w <= 0 or h <= 0:
            return
        bw, bh = self.box_px()
        tw = bw if not self.collapsed else 120
        left = self.corner.endswith("left")
        lower = self.corner.startswith("lower")
        bx = MARGIN_PX if left else w - MARGIN_PX - bw
        tx = MARGIN_PX if left else w - MARGIN_PX - tw
        open_box = self.boxes and not self.collapsed
        if lower:
            by = MARGIN_PX
            ty = MARGIN_PX + (bh if open_box else 0)
        else:
            top = h - MARGIN_PX
            if not left:  # under the view cube (app.view_cube: same corner size rule)
                from app.view_cube import MARGIN_PX as CUBE_MARGIN
                from app.view_cube import SIZE_PX

                top -= min(SIZE_PX, w // 3, h // 3) + CUBE_MARGIN
            ty = top - TITLE_PX
            by = ty - bh
        self._title_rect = (tx, ty, tw, TITLE_PX)
        self._box_rect = (bx, by, bw, bh) if open_box else (0, 0, 0, 0)
        self.title.SetDisplayPosition(int(tx + 4), int(ty + 4))
        for k, b in enumerate(self.boxes):
            b.SetPosition((bx + k * COL_PX) / w, by / h)
            b.SetPosition2(COL_PX / w, bh / h)

    # --- mouse ----------------------------------------------------------------------------------

    @staticmethod
    def _inside(rect, x, y) -> bool:
        rx, ry, rw, rh = rect
        return rw > 0 and rx <= x <= rx + rw and ry <= y <= ry + rh

    def _abort(self, event: str) -> None:
        self._iren.GetCommand(self._tags[event]).SetAbortFlag(1)

    def _hit_title(self, x, y) -> bool:
        return self.isVisible() and self._inside(self._title_rect, x, y)

    def _press(self, obj, _e) -> None:
        if self._hit_title(*obj.GetEventPosition()):
            self._abort("LeftButtonPressEvent")
            self._pressed = True

    def _release(self, obj, _e) -> None:
        if self._pressed:
            self._abort("LeftButtonReleaseEvent")
            self._pressed = False
            self.toggle()

    def _right(self, obj, _e) -> None:
        x, y = obj.GetEventPosition()
        if not (self._hit_title(x, y) or (self.isVisible() and self._inside(self._box_rect, x, y))):
            return
        self._abort("RightButtonPressEvent")
        from PySide6.QtGui import QCursor
        from PySide6.QtWidgets import QMenu, QWidget

        parent = self.plotter if isinstance(self.plotter, QWidget) else None
        m = QMenu(parent)
        m.addActions(self.menu_actions(m))
        m.exec(QCursor.pos())

    def close(self) -> None:
        """Take the key out of the view (its actors and mouse handlers)."""
        for b in self.boxes:
            self.ren.RemoveViewProp(b)
        self.boxes = []
        self.ren.RemoveViewProp(self.title)
        self.ren.RemoveObserver(self._start)
        for tag in self._tags.values():
            self._iren.RemoveObserver(tag)
        self._tags = {}
