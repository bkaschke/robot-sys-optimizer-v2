"""Jog panel, like a teach pendant (ported from the v1 Qt prototype ``proto/qt_viewer/jog.py``):

- the arm per joint, or its TCP along / about the axes of the world, the robot base or the tool;
  - / + buttons that keep jogging while held, steps in mm / deg;
- the external axis (rail / gantry / mobile base / lift): a slider per axis;
- *Home* goes back to the saved home; *Set as home* saves the current joints (one undo step).

Jogging is view state: what is drawn changes, the project does not. Joints for a TCP step come
from the robot's IK nearest the current ones (``core.jog``); a step that leaves the reach or
needs a configuration change is refused with the reason.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from app.undo import QtCommand
from core.jog import AXES, MAX_STEP, jog_pose, nearest_ik
from doc.commands import SetItem

FRAMES = ("Joint", "World", "Robot base", "Tool")
AXIS_TEXT = {"s": "Rail", "x": "X", "y": "Y", "yaw": "Heading", "lift": "Lift"}
SLIDER_STEPS = 1000


class JogPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self._ik = self._ik_of = None
        self._sliders: dict[str, tuple[QSlider, QLabel, float, float]] = {}
        lay = QVBoxLayout(self)
        g = QGroupBox("Arm")
        f = QFormLayout(g)
        self.frame = QComboBox()
        self.frame.addItems(FRAMES)
        self.frame.setToolTip("Jog each joint, or move the tool point along the axes of this frame.")
        self.frame.currentTextChanged.connect(self._frame_changed)
        f.addRow("Frame", self.frame)
        self.step = QDoubleSpinBox()
        self.step.setRange(0.1, 1000)
        self.step.setValue(10)
        self.step.setSuffix(" mm")
        f.addRow("Step", self.step)
        self.turn = QDoubleSpinBox()
        self.turn.setRange(0.1, 90)
        self.turn.setValue(5)
        self.turn.setSuffix(" °")
        f.addRow("Turn", self.turn)
        self.joint_step = QDoubleSpinBox()
        self.joint_step.setRange(0.1, 90)
        self.joint_step.setValue(5)
        self.joint_step.setSuffix(" °")
        f.addRow("Joint step", self.joint_step)
        grid = QGridLayout()
        self.row_labels, self.readouts = [], []
        for k in range(6):
            lab = QLabel()
            grid.addWidget(lab, k, 0)
            for col, sign, text in ((1, -1, "−"), (3, +1, "+")):
                b = QPushButton(text)
                b.setAutoRepeat(True)  # keeps jogging while held
                b.setAutoRepeatInterval(120)
                b.setFixedWidth(36)
                b.clicked.connect(lambda _=False, k=k, s=sign: self.jog(k, s))
                grid.addWidget(b, k, col)
            r = QLabel()
            r.setMinimumWidth(80)
            r.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(r, k, 2)
            self.row_labels.append(lab)
            self.readouts.append(r)
        f.addRow(grid)
        row = QHBoxLayout()
        b = QPushButton("Home")
        b.setToolTip("Back to the saved home joints.")
        b.clicked.connect(self.home)
        row.addWidget(b)
        b = QPushButton("Set as home")
        b.setToolTip(
            "Save the current joints as the robot's home (the arm waits there while the axis moves)."
        )
        b.clicked.connect(self.set_home)
        row.addWidget(b)
        f.addRow(row)
        lay.addWidget(g)
        self.axis_box = QGroupBox("External axis")
        self.axis_form = QFormLayout(self.axis_box)
        lay.addWidget(self.axis_box)
        lay.addStretch(1)
        self._frame_changed()

    # --- state ------------------------------------------------------------------------------

    @property
    def doc(self):
        return self.w.doc

    @property
    def q(self):
        return self.w.view.joints()

    def robot(self):
        return self.doc.robot_model() if self.doc is not None else None

    def refresh(self) -> None:
        """The robot or the axis changed: rebuild the axis sliders and the readout."""
        self._ik = None
        self._build_axis()
        self.update_readout()

    def set_frame(self, name: str) -> None:
        self.frame.setCurrentText(name)

    def _frame_changed(self, *_a) -> None:
        joint = self.frame.currentText() == "Joint"
        r = self.robot()
        n = r.nq if (joint and r is not None) else 6
        names = [f"J{k + 1}" for k in range(n)] if joint else list(AXES)
        for k, lab in enumerate(self.row_labels):
            lab.setText(f"<b>{names[k]}</b>" if k < len(names) else "")
        self.update_readout()

    def update_readout(self) -> None:
        r = self.robot()
        if r is None:
            for x in self.readouts:
                x.setText("")
            return
        if self.frame.currentText() == "Joint":
            vals = [f"{np.degrees(v):.1f}°" for v in self.q]
        else:
            T = self.T_world_tcp()
            from core.transforms import matrix_to_pose

            pose = matrix_to_pose(T)
            vals = [f"{v * 1000:.1f}" for v in pose.xyz] + [f"{np.degrees(v):.1f}°" for v in pose.rpy]
        for k, x in enumerate(self.readouts):
            x.setText(vals[k] if k < len(vals) else "")

    # --- the arm ----------------------------------------------------------------------------

    def _T_flange_tcp(self) -> np.ndarray:
        tm = self.doc.tool_model()
        return tm.T_flange_tcp(tm.ee.tcps[0].name) if tm is not None else np.eye(4)

    def T_world_tcp(self) -> np.ndarray:
        return self.w.view.T_base() @ self.robot().fk(self.q) @ self._T_flange_tcp()

    def _go(self, q) -> bool:
        self.w.view.set_joints(q)
        self.update_readout()
        return True

    def jog(self, k: int, sign: int) -> bool:
        r = self.robot()
        if r is None:
            self.w.say("Choose a robot first (Setup panel).")
            return False
        q = np.array(self.q, float)
        frame = self.frame.currentText()
        if frame == "Joint":
            if k >= r.nq:
                return False
            new = q[k] + sign * np.radians(self.joint_step.value())
            if not r.lower[k] - 1e-9 <= new <= r.upper[k] + 1e-9:
                self.w.say(f"cannot jog: J{k + 1} would leave its limits")
                return False
            q[k] = new
            return self._go(q)
        T = self.T_world_tcp()
        F = {"World": np.eye(4), "Robot base": self.w.view.T_base(), "Tool": T}[frame]
        amount = sign * (self.step.value() / 1000 if k < 3 else np.radians(self.turn.value()))
        T_new = jog_pose(T, F[:3, :3], AXES[k], amount)
        if self._ik is None or self._ik_of is not r:
            from core.ik import make_ik

            self._ik, self._ik_of = make_ik(r), r
        T_bf = np.linalg.inv(self.w.view.T_base()) @ T_new @ np.linalg.inv(self._T_flange_tcp())
        sol = nearest_ik(self._ik, r, T_bf, q)
        if sol is None:
            straight = r.nq >= 3 and abs(np.degrees(q[2])) < 3
            why = (
                "the arm is stretched straight (elbow J3 near 0°): jog J3 in the Joint frame first"
                if straight
                else "out of reach or outside the joint limits"
            )
            self.w.say(f"cannot jog: {why}")
            return False
        if np.max(np.abs(sol - q)) > MAX_STEP:
            self.w.say("cannot jog: the arm would have to change configuration (near a singularity)")
            return False
        return self._go(sol)

    def home(self) -> None:
        self.w.view.set_joints(None)
        self.update_readout()

    def set_home(self) -> bool:
        robot = self.doc.get("robot") if self.doc is not None else None
        if robot is None:
            return False
        q = self.q
        new = robot.model_copy(update={"home_deg": [float(v) for v in np.degrees(q)]})
        self.w.undo_stack.push(QtCommand(SetItem(self.doc, "robot", new, "Set home")))
        self.w.view.set_joints(q)
        return True

    # --- the external axis -------------------------------------------------------------------

    def _carrier(self):
        try:
            c = self.doc.carrier() if self.doc is not None else None
        except Exception:  # noqa: BLE001 - a broken axis setup: no sliders
            return None
        return c if c is not None and c.kind != "static" else None

    def axis_names(self) -> list[str]:
        c = self._carrier()
        return list(c.dofs) if c is not None else []

    def axis_values(self) -> dict:
        c = self._carrier()
        if c is None:
            return {}
        v = self.w.view.axis_v
        return c.clip(v if v is not None else c.values_for_base(self.doc.T_world_base()))

    def _build_axis(self) -> None:
        while self.axis_form.rowCount():
            self.axis_form.removeRow(0)
        self._sliders = {}
        c = self._carrier()
        self.axis_box.setVisible(c is not None)
        if c is None:
            return
        v = self.axis_values()
        for n, (lo, hi) in zip(c.dofs, c.bounds, strict=True):
            s = QSlider(Qt.Orientation.Horizontal)
            s.setRange(0, SLIDER_STEPS)
            lab = QLabel()
            self._sliders[n] = (s, lab, float(lo), float(hi))
            self._show_slider(n, v[n])
            s.valueChanged.connect(lambda i, n=n: self._slider_moved(n, i))
            row = QHBoxLayout()
            row.addWidget(s, 1)
            row.addWidget(lab)
            self.axis_form.addRow(AXIS_TEXT.get(n, n), row)

    def _show_slider(self, n: str, value: float) -> None:
        s, lab, lo, hi = self._sliders[n]
        s.blockSignals(True)
        s.setValue(round((value - lo) / max(hi - lo, 1e-12) * SLIDER_STEPS))
        s.blockSignals(False)
        lab.setText(f"{np.degrees(value):.1f}°" if n == "yaw" else f"{value * 1000:.0f} mm")

    def _slider_moved(self, n: str, i: int) -> None:
        _s, _lab, lo, hi = self._sliders[n]
        self.set_axis_value(n, lo + (hi - lo) * i / SLIDER_STEPS)

    def set_axis_value(self, name: str, value: float) -> None:
        """Move axis ``name`` (m; heading in rad) to ``value``; the arm rides along."""
        v = self.axis_values()
        if name not in v:
            return
        v[name] = float(value)
        self.w.view.set_axis(v)
        if name in self._sliders:
            self._show_slider(name, self.axis_values()[name])
        self.update_readout()
