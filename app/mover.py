"""Move the part, a stay-out zone or a speed zone with a handle in the view (review round
2026-12-02). Selecting one in the model tree shows ``app.gizmo.Gizmo`` at its origin, along the
world axes; a drag moves (arrows) or turns (rings) it, snapped to 10 mm / 5 deg unless View >
Snap moves is off. A whole drag is one undo step (SetItem merge). Typed values: Properties.

The tool (GitHub #8): the handle sits on the connector's end, along the mount frame; an arrow or
ring changes the connector value it stands for (``doc.tool_shape.drag_value``), inside its range."""

from __future__ import annotations

import numpy as np

from app.gizmo import Gizmo
from app.size_handles import SizeHandles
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
        # GitHub #16: a zone's faces, dragged to resize it
        self.sizer = SizeHandles(window.view.plotter, self.size_drag, self.size_start, self.size_end)
        self._z0 = None
        self._T0 = None
        self._n = 0

    # --- which item ---------------------------------------------------------------------------

    def movable(self, item_id: str | None) -> bool:
        doc = self.w.doc
        if doc is None or item_id is None:
            return False
        if item_id == "part":
            return doc.project.part is not None
        if item_id == "tool":
            return doc.tool_model() is not None and doc.robot_model() is not None
        b = doc.get("axis")
        if item_id == "robot":  # the base on a static mount (on an axis: the axis moves it)
            return doc.get("robot") is not None and b.mode != "movable"
        if item_id == "axis":  # the rail / gantry frame, or a mobile base driven (not saved)
            return (
                doc.get("robot") is not None
                and b.mode == "movable"
                and b.carrier in ("rail", "gantry", "mobile")
            )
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
        self._follow_sizes()
        if self.item is None:
            self.gizmo.set_visible(False)
        elif self.item == "tool":
            self._follow_tool()
        else:
            mobile = self._mobile()
            self.gizmo.set_axes((True, True, not mobile), (not mobile, not mobile, True))
            T = np.eye(4)
            T[:3, 3] = self.T_item()[:3, 3]
            self.gizmo.set_pose(T)
            self.gizmo.set_visible(True)
        self.w.view.plotter.render()

    def _zone_index(self) -> int | None:
        if self.item is None or not self.item.startswith("stayouts/"):
            return None
        return int(self.item.split("/", 1)[1])

    def _follow_sizes(self) -> None:
        from doc.zones import face_handles

        i = self._zone_index()
        if i is None or self._z0 is not None and self._z0[1] is None:
            self.sizer.set_handles([])
            return
        self.sizer.set_handles(face_handles(self.w.doc.get("stayouts")[i]))

    # --- a zone's size (GitHub #16) ------------------------------------------------------------

    def size_start(self, face: str) -> None:
        i = self._zone_index()
        self._n += 1
        self._z0 = (i, self.w.doc.get("stayouts")[i]) if i is not None else None

    def size_drag(self, face: str, amount: float) -> None:
        """``amount`` since the press: m outwards along ``face``'s direction."""
        from doc.zones import drag_face

        if self._z0 is None:
            return
        snap = getattr(self.w, "snap_action", None)
        if snap is None or snap.isChecked():
            amount = round(amount / SNAP_M) * SNAP_M
        i, z0 = self._z0
        new = drag_face(z0, face, amount)
        zones = list(self.w.doc.get("stayouts"))
        if new != zones[i]:
            zones[i] = new
            text = f"Resize {new.name or 'zone'}"
            self.w.undo_stack.push(
                QtCommand(SetItem(self.w.doc, "stayouts", zones, text, merge=f"size-{i}-{self._n}"))
            )
        self.follow()

    def size_end(self) -> None:
        self._z0 = None

    def _follow_tool(self) -> None:
        from doc.tool_shape import drag_key

        ee = self.w.doc.get("tool")
        self.gizmo.set_pose(self.T_tool_end())
        self.gizmo.set_axes(
            [drag_key(ee, "move", i) is not None for i in range(3)],
            [drag_key(ee, "turn", i) is not None for i in range(3)],
        )
        self.gizmo.set_visible(True)

    def T_tool_end(self) -> np.ndarray:
        """World pose of the connector's end: at the head, along the mount frame (the frame the
        values are measured in)."""
        tm = self.w.doc.tool_model()
        T_wf = self.w.view._T_world_flange
        T_wf = np.eye(4) if T_wf is None else T_wf
        T = T_wf @ tm.T_flange_mount
        T[:3, 3] = (T_wf @ tm.T_flange_head())[:3, 3]
        return T

    # --- the item's pose ------------------------------------------------------------------------

    def _mobile(self) -> bool:
        return self.item == "axis" and self.w.doc.get("axis").carrier == "mobile"

    def T_item(self) -> np.ndarray:
        doc = self.w.doc
        if self.item == "part":
            return pose_to_matrix(doc.get("part").pose)
        if self.item == "robot":
            return pose_to_matrix(doc.get("robot").base_pose)
        if self.item == "axis":
            return (
                np.asarray(self.w.view.T_base(), float)
                if self._mobile()
                else pose_to_matrix(doc.get("axis").pose)
            )
        i = int(self.item.split("/", 1)[1])
        return pose_to_matrix(doc.get("stayouts")[i].pose)

    def _set(self, T: np.ndarray) -> None:
        doc = self.w.doc
        pose = matrix_to_pose(T)
        merge = f"move-{self.item}-{self._n}"
        if self._mobile():  # driven like the Jog pad: view state, no undo step
            c = doc.carrier()
            T_c = T @ np.linalg.inv(c.T_mount)
            self.w.jog.set_axis_values(
                {"x": T_c[0, 3], "y": T_c[1, 3], "yaw": float(np.arctan2(T_c[1, 0], T_c[0, 0]))}
            )
            return
        if self.item == "robot":
            r = doc.get("robot")
            self.w.undo_stack.push(
                QtCommand(
                    SetItem(
                        doc, "robot", r.model_copy(update={"base_pose": pose}), "Move robot base", merge=merge
                    )
                )
            )
            return
        if self.item == "axis":
            b = doc.get("axis")
            self.w.undo_stack.push(
                QtCommand(
                    SetItem(
                        doc, "axis", b.model_copy(update={"pose": pose}), f"Move {b.carrier}", merge=merge
                    )
                )
            )
            return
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
        if self.item == "tool":
            self._ee0 = self.w.doc.get("tool")
            self._T0 = np.eye(4)
            return
        self._T0 = self.T_item()

    def drag(self, kind: str, axis: int, amount: float) -> None:
        """``amount`` since the press: m along world ``axis`` (move) or rad about it (turn)."""
        if self.item is None or self._T0 is None:
            return
        snap = getattr(self.w, "snap_action", None)
        if snap is None or snap.isChecked():
            step = SNAP_M if kind == "move" else SNAP_RAD
            amount = round(amount / step) * step
        if self.item == "tool":
            self._drag_tool(kind, axis, amount)
            return
        T = self._T0.copy()
        if kind == "move":
            T[axis, 3] += amount
        else:
            rpy = [0.0, 0.0, 0.0]
            rpy[axis] = amount
            T[:3, :3] = rpy_to_matrix(rpy) @ T[:3, :3]
        self._set(T)
        self.follow()

    def _drag_tool(self, kind: str, axis: int, amount: float) -> None:
        from doc.tool_shape import drag_key, drag_value

        new = drag_value(self._ee0, kind, axis, amount)
        doc = self.w.doc
        if new != doc.get("tool"):
            k = drag_key(new, kind, axis)
            self.w.undo_stack.push(
                QtCommand(SetItem(doc, "tool", new, f"Drag connector ({k})", merge=f"move-tool-{self._n}"))
            )
        self.follow()

    def end(self) -> None:
        self._T0 = None
        self._ee0 = None
