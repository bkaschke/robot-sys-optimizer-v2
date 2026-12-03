"""Robot settings in the Setup panel (phase 13; user, 2026-12-02): joint limits and home per joint,
and the speeds the cycle time is worked out with. Every edit is one undo step; the GUI shows deg,
deg/s, mm/s and converts at the boundary."""

from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.undo import QtCommand
from doc.commands import SetItem

# name -> (label, GUI unit, factor GUI -> SI, decimals, tooltip)
SPEEDS = {
    "joint_speed": ("Joint speed", "°/s", math.pi / 180, 1, "Joint moves (capped per joint by the robot)."),
    "joint_acc": ("Joint acceleration", "°/s²", math.pi / 180, 1, ""),
    "joint_jerk": ("Joint jerk", "°/s³", math.pi / 180, 0, "0 = no jerk limit."),
    "process_speed": ("Process speed", "mm/s", 0.001, 0, "Tool speed along the surface (sanding, scanning)."),
    "approach_speed": ("Approach speed", "mm/s", 0.001, 0, "Lifts, approach and retract."),
    "linear_acc": ("Linear acceleration", "mm/s²", 0.001, 0, ""),
    "carrier_speed": ("Carrier speed", "mm/s", 0.001, 0, "Rail, gantry or mobile base between stops."),
    "carrier_acc": ("Carrier acceleration", "mm/s²", 0.001, 0, ""),
    "lift_speed": ("Lift speed", "mm/s", 0.001, 0, ""),
    "settle_s": ("Settle per stop", "s", 1.0, 1, "The carrier settles / localises before the arm starts."),
    "blend_m": (
        "Blend radius",
        "mm",
        0.001,
        1,
        "Exported programs: moves of a run blend by this radius (UR r, FANUC CNT, ABB zone); the last\n"
        "move before a joint move, a carrier move or the end stops exactly. 0 = every move stops exactly.",
    ),
}
COLS = ("Joint", "Min (°)", "Max (°)", "Home (°)")


class RobotSettings(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self._loading = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.toggle = QToolButton()
        self.toggle.setText("Robot settings (joint limits, home, speeds)")
        self.toggle.setCheckable(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        lay.addWidget(self.toggle)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 0, 0)
        g = QGroupBox("Joint limits and home")
        gl = QVBoxLayout(g)
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setToolTip("Double-click a value to change it. Limits can only narrow the robot's own.")
        self.table.itemChanged.connect(self._edited)
        gl.addWidget(self.table)
        b = QPushButton("Robot defaults (limits)")
        b.clicked.connect(lambda: self.use_defaults())
        gl.addWidget(b)
        v.addWidget(g)
        g = QGroupBox("Speeds (cycle time)")
        f = QFormLayout(g)
        self.speeds: dict[str, QDoubleSpinBox] = {}
        for name, (label, unit, _k, dec, tip) in SPEEDS.items():
            s = QDoubleSpinBox()
            s.setRange(0.0, 1e6)
            s.setDecimals(dec)
            s.setSuffix(f" {unit}")
            s.setKeyboardTracking(False)
            if tip:
                s.setToolTip(tip)
            s.valueChanged.connect(lambda val, n=name: None if self._loading else self.set_speed(n, val))
            f.addRow(label, s)
            self.speeds[name] = s
        from PySide6.QtWidgets import QCheckBox

        self.constant = QCheckBox("Constant surface speed")
        self.constant.setToolTip(
            "Process moves run at the process speed all along (ramps only at their ends; slower only\n"
            "where a joint cannot follow, shown in Results). Off: as fast as the limits allow, slowing\n"
            "at corners. Approach, joint and carrier moves are always time-optimal."
        )
        self.constant.toggled.connect(lambda on: None if self._loading else self.set_constant(on))
        f.addRow(self.constant)
        v.addWidget(g)
        body.setVisible(False)
        self.toggle.toggled.connect(body.setVisible)
        lay.addWidget(body)

    @property
    def doc(self):
        return self.w.doc

    # --- values -----------------------------------------------------------------------------

    def _limits_deg(self) -> np.ndarray | None:
        """(nq, 2) effective limits in deg (the project's, else the URDF's)."""
        r = self.doc.robot_model() if self.doc is not None else None
        if r is None:
            return None
        return np.degrees(np.column_stack([r.lower, r.upper]))

    def _home_deg(self) -> np.ndarray | None:
        r = self.doc.robot_model()
        if r is None:
            return None
        h = self.doc.get("robot").home_deg
        if h is not None and len(h) == r.nq:
            return np.asarray(h, float)
        return np.degrees(r.home_q())

    def limit(self, i: int) -> tuple[float, float]:
        L = self._limits_deg()
        return float(L[i, 0]), float(L[i, 1])

    def refresh(self) -> None:
        doc = self.doc
        self._loading = True
        try:
            r = doc.robot_model() if doc is not None else None
            self.table.setRowCount(0 if r is None else r.nq)
            if r is not None:
                L, H = self._limits_deg(), self._home_deg()
                for i, name in enumerate(r.joint_names):
                    it = QTableWidgetItem(name)
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    self.table.setItem(i, 0, it)
                    for c, val in ((1, L[i, 0]), (2, L[i, 1]), (3, H[i])):
                        self.table.setItem(i, c, QTableWidgetItem(f"{val:.1f}"))
                self.table.resizeColumnsToContents()
            if doc is not None:
                cyc = doc.get("cycle")
                for name, s in self.speeds.items():
                    s.setValue(getattr(cyc, name) / SPEEDS[name][2])
                self.constant.setChecked(cyc.constant_process)
        finally:
            self._loading = False

    def _edited(self, it: QTableWidgetItem) -> None:
        if self._loading:
            return
        try:
            val = float(it.text().replace("°", "").strip())
        except ValueError:
            self.w.say(f"Not a number: {it.text()!r}")
            self.refresh()
            return
        i, c = it.row(), it.column()
        ok = (
            self.set_limit(i, lo=val)
            if c == 1
            else self.set_limit(i, hi=val)
            if c == 2
            else self.set_home(i, val)
        )
        if not ok:
            self.refresh()

    # --- edits (one undo step each) ---------------------------------------------------------

    def _push_robot(self, new, text: str) -> bool:
        if new == self.doc.get("robot"):
            return False
        try:
            self.doc.validate({"robot": new})
        except ValueError as e:
            self.w.say(f"Not changed: {e}")
            return False
        self.w.undo_stack.push(QtCommand(SetItem(self.doc, "robot", new, text)))
        return True

    def set_limit(self, i: int, lo: float | None = None, hi: float | None = None) -> bool:
        """Joint ``i``'s limits (deg); refused when min >= max, outside the robot's own range or
        when the home pose would lie outside."""
        r = self.doc.robot_model() if self.doc is not None else None
        if r is None:
            return False
        L = self._limits_deg()
        lo = L[i, 0] if lo is None else float(lo)
        hi = L[i, 1] if hi is None else float(hi)
        ulo, uhi = np.degrees(r.urdf_lower[i]), np.degrees(r.urdf_upper[i])
        name = r.joint_names[i]
        if lo >= hi:
            self.w.say(f"{name}: the minimum must be below the maximum.")
            return False
        if lo < ulo - 1e-6 or hi > uhi + 1e-6:
            self.w.say(f"{name}: limits must stay inside the robot's own {ulo:.1f} to {uhi:.1f}°.")
            return False
        h = self._home_deg()[i]
        if not lo - 1e-6 <= h <= hi + 1e-6:
            self.w.say(
                f"{name}: the home pose ({h:.1f}°) would be outside {lo:.1f} to {hi:.1f}°; move home first."
            )
            return False
        L[i] = (lo, hi)
        new = self.doc.get("robot").model_copy(
            update={"joint_limits_deg": [(float(a), float(b)) for a, b in L]}
        )
        return self._push_robot(new, f"Joint limits {name}: {lo:.1f} to {hi:.1f}°")

    def use_defaults(self) -> bool:
        new = self.doc.get("robot").model_copy(update={"joint_limits_deg": None})
        return self._push_robot(new, "Joint limits: robot defaults")

    def set_home(self, i: int, deg: float) -> bool:
        r = self.doc.robot_model()
        lo, hi = self.limit(i)
        if not lo - 1e-6 <= deg <= hi + 1e-6:
            self.w.say(f"{r.joint_names[i]}: home must lie within {lo:.1f} to {hi:.1f}°.")
            return False
        H = self._home_deg()
        H[i] = float(deg)
        new = self.doc.get("robot").model_copy(update={"home_deg": [float(v) for v in H]})
        return self._push_robot(new, f"Home {r.joint_names[i]}: {deg:.1f}°")

    def set_constant(self, on: bool) -> None:
        """Constant surface speed on / off (one undo step)."""
        cur = self.doc.get("cycle")
        if cur.constant_process != bool(on):
            new = cur.model_copy(update={"constant_process": bool(on)})
            text = f"Constant surface speed {'on' if on else 'off'}"
            self.w.undo_stack.push(QtCommand(SetItem(self.doc, "cycle", new, text)))

    def set_speed(self, name: str, shown: float) -> bool:
        """A cycle speed in the GUI's unit (deg/s, mm/s, ...); one undo step."""
        doc = self.doc
        if doc is None:
            return False
        cur = doc.get("cycle")
        try:
            new = type(cur).model_validate({**cur.model_dump(), name: float(shown) * SPEEDS[name][2]})
        except ValueError as e:
            self.w.say(f"Not changed: {e}")
            self.refresh()
            return False
        if new == cur:
            return False
        label, unit = SPEEDS[name][0], SPEEDS[name][1]
        self.w.undo_stack.push(QtCommand(SetItem(doc, "cycle", new, f"{label} {shown:g} {unit}")))
        return True
