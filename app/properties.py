"""The properties panel (design 7.1): settings of the selected item, common ones first, units in mm /
deg with suffixes. Every change is an undoable command; held arrows / typing in one field merge into
one undo step until the field loses focus or Enter is pressed.

Phase 2: pose of the part and of the robot base (X, Y, Z, Rz); other items show a summary.
"""

from __future__ import annotations

import math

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
        self.summary = QLabel()
        self.summary.setWordWrap(True)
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
        if top in ("part", "robot") and value is not None and k == top:
            pose = getattr(value, _pose_field(top))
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
        if value is None:
            return "Not set."
        if k.startswith("targets/"):
            name = k.split("/", 1)[1]
            n = sum(1 for p in self.doc.get("targets").points if p.group == name)
            return f"{n} points."
        if k == "axis":
            b = value
            return (
                "Fixed base."
                if b.mode != "movable"
                else f"{b.carrier}: travel {b.joints.model_dump(exclude_none=True)}"
            )
        if k == "tool":
            return f"{value.name}: {len(value.tcps)} TCP(s)."
        if k == "stayouts":
            return f"{len(value)} zone(s)."
        return ""

    def _changed(self, _v: float) -> None:
        k, doc = self.item, self.doc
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
