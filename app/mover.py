"""Move the part, a stay-out zone or a speed zone with a handle in the view (review round
2026-12-02). Selecting one in the model tree shows ``app.gizmo.Gizmo`` at its origin, along the
world axes; a drag moves (arrows) or turns (rings) it, snapped to 10 mm / 5 deg unless View >
Snap moves is off. A whole drag is one undo step (SetItem merge). Typed values: Properties."""

from __future__ import annotations

import numpy as np

from app.gizmo import Gizmo
from app.undo import QtCommand
from core.transforms import matrix_to_pose, pose_to_matrix, rpy_to_matrix
from doc.commands import SetItem

SNAP_M = 0.010
SNAP_RAD = np.radians(5.0)


class Mover:
    def __init__(self, window):
        self.w = window
        self.item: str | None = None
        self.gizmo = Gizmo(window.view.plotter, self.drag, self.start, self.end, size=0.15)
        self._T0 = None
        self._n = 0

    # --- which item ---------------------------------------------------------------------------

    def movable(self, item_id: str | None) -> bool:
        doc = self.w.doc
        if doc is None or item_id is None:
            return False
        if item_id == "part":
            return doc.project.part is not None
        if item_id.startswith("stayouts/"):
            i = int(item_id.split("/", 1)[1])
            zones = doc.get("stayouts")
            return 0 <= i < len(zones) and zones[i].attach == "fixed"
        return False

    def attach(self, item_id: str | None) -> None:
        """Show the handle on ``item_id`` (tree selection), or hide it."""
        self.item = item_id if self.movable(item_id) else None
        self.follow()

    def follow(self) -> None:
        """Place the handle on the item again (after an edit, undo, or the item gone)."""
        if self.item is not None and not self.movable(self.item):
            self.item = None
        if self.item is None:
            self.gizmo.set_visible(False)
        else:
            T = np.eye(4)
            T[:3, 3] = self.T_item()[:3, 3]
            self.gizmo.set_pose(T)
            self.gizmo.set_visible(True)
        self.w.view.plotter.render()

    # --- the item's pose ------------------------------------------------------------------------

    def T_item(self) -> np.ndarray:
        doc = self.w.doc
        if self.item == "part":
            return pose_to_matrix(doc.get("part").pose)
        i = int(self.item.split("/", 1)[1])
        return pose_to_matrix(doc.get("stayouts")[i].pose)

    def _set(self, T: np.ndarray) -> None:
        doc = self.w.doc
        pose = matrix_to_pose(T)
        merge = f"move-{self.item}-{self._n}"
        if self.item == "part":
            new, item, text = doc.get("part").model_copy(update={"pose": pose}), "part", "Move part"
        else:
            i = int(self.item.split("/", 1)[1])
            zones = list(doc.get("stayouts"))
            zones[i] = zones[i].model_copy(update={"pose": pose})
            new, item, text = zones, "stayouts", f"Move {zones[i].name or 'zone'}"
        self.w.undo_stack.push(QtCommand(SetItem(doc, item, new, text, merge=merge)))

    # --- a drag -------------------------------------------------------------------------------------

    def start(self) -> None:
        self._n += 1
        self._T0 = self.T_item()

    def drag(self, kind: str, axis: int, amount: float) -> None:
        """``amount`` since the press: m along world ``axis`` (move) or rad about it (turn)."""
        if self.item is None or self._T0 is None:
            return
        snap = getattr(self.w, "snap_action", None)
        if snap is None or snap.isChecked():
            step = SNAP_M if kind == "move" else SNAP_RAD
            amount = round(amount / step) * step
        T = self._T0.copy()
        if kind == "move":
            T[axis, 3] += amount
        else:
            rpy = [0.0, 0.0, 0.0]
            rpy[axis] = amount
            T[:3, :3] = rpy_to_matrix(rpy) @ T[:3, :3]
        self._set(T)
        self.follow()

    def end(self) -> None:
        self._T0 = None
