"""The properties panel (design 7.1): settings of the selected item, common ones first, units in mm /
deg with suffixes. Every change is an undoable command; held arrows / typing in one field merge into
one undo step until the field loses focus or Enter is pressed.

Phase 2: pose of the part and of the robot base (X, Y, Z, Rz); other items show a summary.
"""

from __future__ import annotations

import math

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDoubleSpinBox, QFormLayout, QGroupBox, QLabel, QVBoxLayout, QWidget

from app.undo import QtCommand
from doc.commands import SetItem

POSE_FIELDS = (("x", "X", " mm"), ("y", "Y", " mm"), ("z", "Z", " mm"), ("rz", "Rz", " °"))
TIPS = {
    "part": "Where the part sits in the cell (its file's origin, in world coordinates).",
    "robot": "Where the robot base sits (world). On an external axis this is the start position.",
}


def _pose_field(item: str):
    return "pose" if item == "part" else "base_pose"


class PropertiesPanel(QWidget):
    def __init__(self, undo_stack, parent=None):
        super().__init__(parent)
        self.undo_stack = undo_stack
        self.doc = None
        self.item: str | None = None
        self._edit = 0  # bumped when a field finishes editing: the next change is a new undo step
        lay = QVBoxLayout(self)
        self.title = QLabel("Select an item in the model tree.")
        self.title.setWordWrap(True)
        lay.addWidget(self.title)
        self.pose_box = QGroupBox("Position")
        form = QFormLayout(self.pose_box)
        self.fields: dict[str, QDoubleSpinBox] = {}
        for key, label, suffix in POSE_FIELDS:
            s = QDoubleSpinBox()
            s.setDecimals(1)
            s.setRange(-1e6, 1e6) if key != "rz" else s.setRange(-180.0, 180.0)
            s.setSuffix(suffix)
            s.setSingleStep(10.0 if key != "rz" else 5.0)
            s.setKeyboardTracking(False)
            s.valueChanged.connect(self._changed)
            s.editingFinished.connect(self._finished)
            form.addRow(label, s)
            self.fields[key] = s
        lay.addWidget(self.pose_box)
        from app.zone_editor import ZoneEditor

        # GitHub #16: a zone's name, shape and sizes
        self.zone_editor = ZoneEditor(lambda: self.doc, undo_stack)
        lay.addWidget(self.zone_editor)
        self.zone_editor.hide()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)  # copy values
        lay.addWidget(self.summary)
        lay.addStretch(1)
        self.pose_box.hide()

    def set_document(self, doc) -> None:
        self.doc, self.item = doc, None
        self.show_item(None)

    def show_item(self, item_id: str | None) -> None:
        self.item = item_id
        self.reload()

    def reload(self) -> None:
        """Show the document's current values (after an edit, undo or redo) without new commands."""
        k, doc = self.item, self.doc
        self.pose_box.hide()
        self.summary.setText("")
        if doc is None or k is None:
            self.title.setText("Select an item in the model tree.")
            return
        top = k.split("/", 1)[0]
        value = doc.get(top) if top in ("part", "robot", "tool", "axis", "stayouts", "targets") else None
        self.title.setText(f"<b>{k}</b><br>{TIPS.get(top, '')}")
        zone = self._zone(k)
        self.zone_editor.setVisible(zone is not None)
        self.zone_editor.set_index(int(k.split("/", 1)[1]) if zone is not None else None)
        if zone is not None or (top in ("part", "robot") and value is not None and k == top):
            pose = zone.pose if zone is not None else getattr(value, _pose_field(top))
            vals = {
                "x": pose.xyz[0] * 1000,
                "y": pose.xyz[1] * 1000,
                "z": pose.xyz[2] * 1000,
                "rz": math.degrees(pose.rpy[2]),
            }
            for key, s in self.fields.items():
                s.blockSignals(True)
                s.setValue(vals[key])
                s.blockSignals(False)
            self.pose_box.show()
        self.summary.setText(self._summary(k, value))

    def _summary(self, k: str, value) -> str:
        """What the item is, in a few lines (review round 2026-12-02: every tree row has some)."""
        doc = self.doc
        top = k.split("/", 1)[0]
        if top == "point":  # GitHub #3: a target's 6-DOF frame in the part frame
            from doc.target_select import info_text, point_info

            try:
                return info_text(point_info(doc, int(k.split("/", 1)[1])))
            except KeyError:
                return "This target is gone."
        if top == "more":
            return "Click to list more of this group's points."
        if top == "studies":
            n = len(doc.get("results"))
            return f"{n} plan(s), best first. Click one to show it; right-click to build its paths."
        if top == "study":
            return self._plan_summary(k.split("/", 1)[1])
        if top == "overlays":
            return "What is drawn on the part for the plan selected above (tick to show)."
        if top == "overlay":
            return {
                "overlay/cov": "The part painted by the stop that covers each area (right-click: colour by).",
                "overlay/markers": "A numbered disc on the floor at each stop.",
                "overlay/ghosts": "A see-through robot at every stop at once.",
                "overlay/envelope": "Where the robot reaches from each stop.",
                "overlay/base_map": "How good each floor position is for the robot base.",
            }.get(k, "")
        if value is None or (top == "part" and doc.project.part is None):
            return "Not set."
        if k == "part":
            m = doc.part_mesh()
            ex = m.extents * 1000
            name = doc.project.part.mesh.replace("\\", "/").rsplit("/", 1)[-1]
            return (
                f"{name}: {ex[0]:.0f} x {ex[1]:.0f} x {ex[2]:.0f} mm, {len(m.faces)} triangles "
                f"(file units: {doc.project.part.units}, scale {doc.project.part.scale:g}; right-click "
                "Part ▸ Units / scale... to change)."
            )
        if k == "targets":
            return f"{len(value.points)} points in {len(value.groups)} group(s)."
        if k.startswith("targets/"):
            name = k.split("/", 1)[1]
            n = sum(1 for p in value.points if p.group == name)
            g = next((g for g in value.groups if g.name == name), None)
            if g is None:
                return f"{n} points."
            so = getattr(g, "standoff_m", None)
            so_txt = f", stand-off {so[0] * 1000:.0f}-{so[1] * 1000:.0f} mm" if so else ""
            return f"{n} points; tool may tilt {getattr(g, 'tilt_deg', 0):g}°{so_txt}."
        if k == "robot":
            r = doc.robot_model()
            nq = f", {r.nq} joints" if r is not None else ""
            return f"{value.name or value.urdf}{nq}."
        if k == "axis":
            b = value
            return (
                "Fixed base."
                if b.mode != "movable"
                else f"{b.carrier}: travel {b.joints.model_dump(exclude_none=True)}"
            )
        if k == "tool":
            tcps = ", ".join(c.name for c in value.tcps)
            return (
                f"{value.name}: {len(value.tcps)} TCP(s) ({tcps}); process {getattr(value, 'process', '-')}."
            )
        if k == "stayouts":
            return f"{len(value)} zone(s). Right-click: opacity."
        return k

    def _plan_summary(self, key: str) -> str:
        doc = self.doc
        sol = next((s for s in doc.get("results") if s.key == key), None)
        if sol is None:
            return "Not found."
        n = len(doc.get("targets").points)
        changed = doc.out_of_date(key)
        state = "up to date" if not changed else ("from v1" if changed == ["v1"] else "out of date")
        return (
            f"{sol.label or key}: {len(sol.stations)} stop(s), {len(sol.assignment)} of {n} points "
            f"reached, cost {sol.cost:.3f}; {state}."
        )

    def _zone(self, k: str | None):
        """The stay-out / speed zone of tree row ``stayouts/<i>``, else None."""
        if self.doc is None or not k or not k.startswith("stayouts/"):
            return None
        i = int(k.split("/", 1)[1])
        zones = self.doc.get("stayouts")
        return zones[i] if 0 <= i < len(zones) else None

    def _zone_changed(self, k: str) -> None:
        i = int(k.split("/", 1)[1])
        zones = list(self.doc.get("stayouts"))
        pose, f = zones[i].pose, self.fields
        xyz = (f["x"].value() / 1000, f["y"].value() / 1000, f["z"].value() / 1000)
        rpy = (pose.rpy[0], pose.rpy[1], math.radians(f["rz"].value()))
        zones[i] = zones[i].model_copy(update={"pose": pose.model_copy(update={"xyz": xyz, "rpy": rpy})})
        text = f"Move {zones[i].name or 'zone'}"
        self.undo_stack.push(QtCommand(SetItem(self.doc, "stayouts", zones, text, merge=f"{k}-{self._edit}")))

    def _changed(self, _v: float) -> None:
        k, doc = self.item, self.doc
        if doc is not None and self._zone(k) is not None:
            self._zone_changed(k)
            return
        if doc is None or k not in ("part", "robot"):
            return
        value = doc.get(k)
        name = _pose_field(k)
        pose = getattr(value, name)
        f = self.fields
        xyz = (f["x"].value() / 1000, f["y"].value() / 1000, f["z"].value() / 1000)
        rpy = (pose.rpy[0], pose.rpy[1], math.radians(f["rz"].value()))
        new = value.model_copy(update={name: pose.model_copy(update={"xyz": xyz, "rpy": rpy})})
        text = "Move part" if k == "part" else "Move robot base"
        self.undo_stack.push(QtCommand(SetItem(doc, k, new, text, merge=f"{k}-pose-{self._edit}")))

    def _finished(self) -> None:
        self._edit += 1
