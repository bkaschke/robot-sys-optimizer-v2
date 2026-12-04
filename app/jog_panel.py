"""Jog panel, like a teach pendant (ported from the v1 Qt prototype ``proto/qt_viewer/jog.py``):

- the arm per joint, or its TCP along / about the axes of the world, the robot base or the tool;
  - / + buttons: *Continuous* moves while held at the chosen speed (% of 250 mm/s, 45 deg/s);
    *Step* moves one increment (mm / deg) per click;
- the external axis (rail / gantry / mobile base / lift): a slider per axis;
- *Home* goes back to the saved home; *Set as home* saves the current joints (one undo step).

Jogging is view state: what is drawn changes, the project does not. Joints for a TCP step come
from the robot's IK nearest the current ones (``core.jog``); a step that leaves the reach or
needs a configuration change is refused with the reason.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, QTimer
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
from doc.mobile_jog import free_clip, step

FRAMES = ("Joint", "World", "Robot base", "Tool")
AXIS_TEXT = {"s": "Rail", "x": "X", "y": "Y", "yaw": "Heading", "lift": "Lift"}
SLIDER_STEPS = 1000
TICK_S = 0.040  # continuous jog: one move every 40 ms while a button is held
FULL_SPEED = {"move": 0.25, "turn": np.radians(45.0), "joint": np.radians(45.0)}  # at 100 %


ARROWS = {  # name -> (text, forward, left, turn) as multiples of the step / turn step
    "forward": ("↑", 1, 0, 0),
    "back": ("↓", -1, 0, 0),
    "left": ("←", 0, 1, 0),
    "right": ("→", 0, -1, 0),
    "turn_left": ("⟲", 0, 0, 1),
    "turn_right": ("⟳", 0, 0, -1),
}
DRIVE_STEPS_MM = (10, 50, 100, 500)
TURN_STEPS_DEG = (1, 5, 15)


class JogPanel(QWidget):
    MAX_DRIVE = 0.5  # m/s with the pad at its edge (GitHub #4)
    MAX_TURN = np.radians(30.0)  # rad/s with the turn slider at its end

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
        self.mode = QComboBox()
        self.mode.addItems(["Continuous", "Step"])
        self.mode.setToolTip("Continuous: moves while a button is held. Step: one increment per click.")
        self.mode.currentTextChanged.connect(lambda _t: self._mode_changed())
        f.addRow("Mode", self.mode)
        self.speed = QSlider(Qt.Orientation.Horizontal)
        self.speed.setRange(1, 100)
        self.speed.setValue(25)
        self.speed_label = QLabel()
        self.speed.valueChanged.connect(lambda v: self.speed_label.setText(f"{v} %"))
        self.speed.setToolTip("Jog speed: 100 % = 250 mm/s along, 45 deg/s about an axis or per joint.")
        sp = QHBoxLayout()
        sp.addWidget(self.speed, 1)
        sp.addWidget(self.speed_label)
        self.speed_row = QWidget()
        self.speed_row.setLayout(sp)
        sp.setContentsMargins(0, 0, 0, 0)
        f.addRow("Speed", self.speed_row)
        self.speed_label.setText("25 %")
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
        self._form = f
        self._timer = QTimer(self)
        self._timer.setInterval(round(TICK_S * 1000))
        self._timer.timeout.connect(self._tick)
        self._held: tuple[int, int] | None = None
        grid = QGridLayout()
        self.row_labels, self.readouts, self.buttons = [], [], []
        for k in range(6):
            lab = QLabel()
            grid.addWidget(lab, k, 0)
            pair = []
            for col, sign, text in ((1, -1, "−"), (3, +1, "+")):
                b = QPushButton(text)
                b.setFixedWidth(36)
                b.pressed.connect(lambda k=k, s=sign: self._pressed(k, s))
                b.released.connect(self.stop)
                b.clicked.connect(lambda _=False, k=k, s=sign: self._clicked(k, s))
                grid.addWidget(b, k, col)
                pair.append(b)
            self.buttons.append(pair)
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
        self._spins: dict = {}
        self._build_drive()
        lay.addWidget(self.drive_box)
        lay.addStretch(1)
        self._frame_changed()
        self._mode_changed()

    # --- speed / step ----------------------------------------------------------------------------

    def continuous(self) -> bool:
        return self.mode.currentText() == "Continuous"

    def _mode_changed(self) -> None:
        cont = self.continuous()
        self.stop()
        for wdg, show in (
            (self.speed_row, cont),
            (self.step, not cont),
            (self.turn, not cont),
            (self.joint_step, not cont),
        ):
            wdg.setVisible(show)
            lab = self._form.labelForField(wdg)
            if lab is not None:
                lab.setVisible(show)

    def tick_amount(self, k: int) -> float:
        """How far one continuous tick moves axis ``k`` (m, or rad) at the chosen speed."""
        kind = "joint" if self.frame.currentText() == "Joint" else ("move" if k < 3 else "turn")
        return FULL_SPEED[kind] * self.speed.value() / 100 * TICK_S

    def start(self, k: int, sign: int) -> None:
        """Continuous jog of axis ``k`` in direction ``sign`` until stop()."""
        self._held = (k, sign)
        self._tick()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self._held = None

    def _tick(self) -> None:
        if self._held is None:
            return
        k, sign = self._held
        if not self.jog(k, sign, self.tick_amount(k)):
            self.stop()  # a limit or the reach: stop rather than retry every tick

    def _pressed(self, k: int, sign: int) -> None:
        if self.continuous():
            self.start(k, sign)

    def _clicked(self, k: int, sign: int) -> None:
        if not self.continuous():
            self.jog(k, sign)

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

    def jog(self, k: int, sign: int, amount: float | None = None) -> bool:
        """Move axis ``k`` by ``amount`` (m or rad) in direction ``sign``; None: the step boxes."""
        r = self.robot()
        if r is None:
            self.w.say("Choose a robot first (Setup panel).")
            return False
        q = np.array(self.q, float)
        frame = self.frame.currentText()
        if frame == "Joint":
            if k >= r.nq:
                return False
            new = q[k] + sign * (np.radians(self.joint_step.value()) if amount is None else amount)
            if not r.lower[k] - 1e-9 <= new <= r.upper[k] + 1e-9:
                self.w.say(f"cannot jog: J{k + 1} would leave its limits")
                return False
            q[k] = new
            return self._go(q)
        T = self.T_world_tcp()
        F = {"World": np.eye(4), "Robot base": self.w.view.T_base(), "Tool": T}[frame]
        if amount is None:
            amount = self.step.value() / 1000 if k < 3 else np.radians(self.turn.value())
        T_new = jog_pose(T, F[:3, :3], AXES[k], sign * amount)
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
        return free_clip(c, v if v is not None else c.values_for_base(self.doc.T_world_base()))

    # --- driving a mobile base (GitHub #4) ---------------------------------------------------

    def _build_drive(self) -> None:
        from PySide6.QtWidgets import QSizePolicy

        from app.joy_pad import JoyPad

        box = QGroupBox("Drive (mobile base)")
        f = QFormLayout(box)
        self.drive_step = QComboBox()
        for mm in DRIVE_STEPS_MM:
            self.drive_step.addItem(f"{mm} mm", mm / 1000)
        self.drive_step.setCurrentIndex(2)
        self.drive_turn = QComboBox()
        for d in TURN_STEPS_DEG:
            self.drive_turn.addItem(f"{d}°", float(np.radians(d)))
        self.drive_turn.setCurrentIndex(1)
        steps = QHBoxLayout()
        steps.addWidget(self.drive_step)
        steps.addWidget(self.drive_turn)
        f.addRow("Step / turn", steps)
        self.drive_frame = QComboBox()
        self.drive_frame.addItems(["Base", "World"])
        self.drive_frame.setToolTip("Base: forward is the base's front. World: forward is +x, left is +y.")
        f.addRow("Frame", self.drive_frame)
        grid = QGridLayout()
        cells = {
            "turn_left": (0, 0),
            "forward": (0, 1),
            "turn_right": (0, 2),
            "left": (1, 0),
            "back": (1, 1),
            "right": (1, 2),
        }
        self.arrow_buttons = {}
        for name, (r, c) in cells.items():
            b = QPushButton(ARROWS[name][0])
            b.setAutoRepeat(True)  # held: repeats
            b.setAutoRepeatDelay(350)
            b.setAutoRepeatInterval(100)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.setToolTip(f"Drive {name.replace('_', ' ')} by one step (hold to repeat).")
            b.clicked.connect(lambda _=False, n=name: self.arrow(n))
            grid.addWidget(b, r, c)
            self.arrow_buttons[name] = b
        f.addRow(grid)
        self.pad = JoyPad()
        self.turn_slider = QSlider(Qt.Orientation.Horizontal)
        self.turn_slider.setRange(-100, 100)
        self.turn_slider.setToolTip("Turn while held: left = counter-clockwise; it springs back.")
        self.turn_slider.sliderReleased.connect(lambda: self.turn_slider.setValue(0))
        padrow = QVBoxLayout()
        padrow.addWidget(self.pad, 0, Qt.AlignmentFlag.AlignHCenter)
        padrow.addWidget(self.turn_slider)
        f.addRow(padrow)
        self._drive_timer = QTimer(self)
        self._drive_timer.setInterval(50)
        self._drive_timer.timeout.connect(lambda: self.drive_tick(0.05))
        self.pad.moved.connect(lambda *_: self._drive_follow())
        self.turn_slider.valueChanged.connect(lambda *_: self._drive_follow())
        box.setVisible(False)
        self.drive_box = box

    def _drive_follow(self) -> None:
        on = self.pad.active() or self.turn_slider.value() != 0
        if on and not self._drive_timer.isActive():
            self._drive_timer.start()
        elif not on:
            self._drive_timer.stop()

    def _drive(self, forward: float, left: float, turn: float) -> None:
        v = self.axis_values()
        if "x" not in v or "yaw" not in v:
            return
        self.w.view.set_axis(step(v, forward, left, turn, self.drive_frame.currentText().lower()))
        self._show_axis()
        self.update_readout()

    def arrow(self, name: str) -> None:
        _t, fw, lf, tn = ARROWS[name]
        d, a = float(self.drive_step.currentData()), float(self.drive_turn.currentData())
        self._drive(fw * d, lf * d, tn * a)

    def drive_tick(self, dt: float) -> None:
        """One step of the pad / turn slider, ``dt`` seconds long."""
        s = self.MAX_DRIVE * dt
        turn = -self.turn_slider.value() / 100 * self.MAX_TURN * dt
        if self.pad.active() or turn:
            self._drive(self.pad.vy * s, -self.pad.vx * s, turn)

    def _show_axis(self) -> None:
        v = self.axis_values()
        for n in self._sliders:
            self._show_slider(n, v[n])
        for n, sp in self._spins.items():
            sp.blockSignals(True)
            sp.setValue(v[n] * 1000)
            sp.blockSignals(False)

    def _build_axis(self) -> None:
        while self.axis_form.rowCount():
            self.axis_form.removeRow(0)
        self._sliders = {}
        self._spins = {}
        c = self._carrier()
        self.axis_box.setVisible(c is not None)
        mobile = c is not None and c.kind == "mobile"
        self.drive_box.setVisible(mobile)
        if c is None:
            return
        v = self.axis_values()
        for n, (lo, hi) in zip(c.dofs, c.bounds, strict=True):
            if mobile and n in ("x", "y"):  # GitHub #4: no limits on the floor
                sp = QDoubleSpinBox()
                sp.setRange(-1e7, 1e7)
                sp.setDecimals(0)
                sp.setSuffix(" mm")
                sp.setValue(v[n] * 1000)
                sp.valueChanged.connect(lambda mm, n=n: self.set_axis_value(n, mm / 1000))
                self._spins[n] = sp
                self.axis_form.addRow(AXIS_TEXT.get(n, n), sp)
                continue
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

    def set_axis_values(self, values: dict) -> None:
        """Move several axes at once (m; heading in rad), e.g. a mobile base dragged in the view."""
        v = self.axis_values()
        v.update({k: float(x) for k, x in values.items() if k in v})
        self.w.view.set_axis(v)
        self._show_axis()
        self.update_readout()

    def set_axis_value(self, name: str, value: float) -> None:
        """Move axis ``name`` (m; heading in rad) to ``value``; the arm rides along."""
        v = self.axis_values()
        if name not in v:
            return
        v[name] = float(value)
        self.w.view.set_axis(v)
        self._show_axis()
        self.update_readout()
