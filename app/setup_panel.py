"""The Setup panel (design phase 4): robot, how it is mounted, the system that carries it (as a list
of DOFs with ranges and when each may change), the end effector (library or STEP / STL import,
snapped to the flange by a STEP datum) and stay-out boxes.

Each method is one undo step; a refused change says why (``window.say``) and changes nothing.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import numpy as np
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.undo import QtCommand
from core.schema import Pose, Robot
from core.transforms import matrix_to_pose, pose_to_matrix
from doc.commands import SetItem, SetItems
from doc.mounting import LABELS as MOUNT_LABELS
from doc.mounting import robot_pose, tool_on_datum
from doc.system import LABELS as SYSTEM_LABELS
from doc.system import MOBILE, SYSTEMS, WHEN, WHEN_LABELS, SystemSettings, dof_list, make_base, set_range
from doc.system import set_when as system_set_when

STATIC_MOUNTS = ("floor", "wall", "ceiling", "angled", "pedestal")


class SetupPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self._loading = False
        self._datums: list = []
        self._datums_of: str | None = None
        lay = QVBoxLayout(self)

        g = QGroupBox("Robot")
        f = QFormLayout(g)
        self.robot = QComboBox()
        self.robot.addItem("(none)", None)
        from core.robot import list_robots

        for name in list_robots():
            self.robot.addItem(name, name)
        self.robot.activated.connect(lambda _i: self._ui(lambda: self._robot_chosen()))
        row = QHBoxLayout()
        row.addWidget(self.robot, 1)
        b = QPushButton("Import URDF...")
        b.setToolTip(
            "A robot from a URDF folder or .zip (with its meshes): copied into the project. Display, "
            "jogging and the reach check work; planning needs a built-in robot (analytic IK)."
        )
        b.clicked.connect(self._import_robot_dialog)
        row.addWidget(b)
        f.addRow("Model", row)
        self.mount = QComboBox()
        for m in STATIC_MOUNTS:
            self.mount.addItem(MOUNT_LABELS[m], m)
        self.mount.setToolTip("How a robot without an external axis stands.")
        self.mount_h = QDoubleSpinBox()
        self.mount_h.setRange(-10000, 10000)
        self.mount_h.setSuffix(" mm")
        self.mount_h.setValue(700)
        self.mount_h.setToolTip("Pedestal height, or the height of the wall / ceiling mount.")
        self.mount_a = QDoubleSpinBox()
        self.mount_a.setRange(-90, 90)
        self.mount_a.setSuffix(" °")
        row = QHBoxLayout()
        row.addWidget(self.mount, 1)
        row.addWidget(self.mount_h)
        b = QPushButton("Apply")
        b.clicked.connect(
            lambda: self._ui(
                lambda: self.set_mount(
                    self.mount.currentData(), self.mount_h.value() / 1000, self.mount_a.value()
                )
            )
        )
        row.addWidget(b)
        f.addRow("Mount", row)
        f.addRow("Plate angle", self.mount_a)
        lay.addWidget(g)
        from app.robot_settings import RobotSettings

        self.robot_settings = RobotSettings(window)
        lay.addWidget(self.robot_settings)

        g = QGroupBox("External axis")
        f = QFormLayout(g)
        self.system = QComboBox()
        for k in SYSTEMS:
            self.system.addItem(SYSTEM_LABELS[k], k)
        self.system.activated.connect(lambda _i: self._ui(lambda: self.set_system(self.system.currentData())))
        f.addRow("System", self.system)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Axis", "Min", "Max", "May change"])
        self.table.verticalHeader().setVisible(False)
        self.table.setToolTip("Travel range of each axis (mm, heading in degrees) and when it may move.")
        self.table.cellChanged.connect(self._cell_changed)
        f.addRow(self.table)
        self.drive = QComboBox()
        self.drive.addItem("Omnidirectional (drives straight)", "omni")
        self.drive.addItem("Differential drive (turn, drive, turn)", "diff")
        self.drive.activated.connect(lambda _i: self._ui(lambda: self.set_drive(self.drive.currentData())))
        f.addRow("Drive", self.drive)
        lay.addWidget(g)
        lay.addWidget(self._contour_box())

        g = QGroupBox("End effector")
        f = QFormLayout(g)
        self.tool = QComboBox()
        self.tool.addItem("(none)", None)
        from core.tool import list_tools

        for name in list_tools():
            self.tool.addItem(name, name)
        self.tool.activated.connect(lambda _i: self._ui(lambda: self.set_tool(self.tool.currentData())))
        row = QHBoxLayout()
        row.addWidget(self.tool, 1)
        b = QPushButton("Import...")
        b.setToolTip("A tool from one STEP / STL file; STEP coordinate systems place it on the flange.")
        b.clicked.connect(self._import_dialog)
        row.addWidget(b)
        f.addRow("Tool", row)
        self.datum = QComboBox()
        self.flip = QCheckBox("Flip (its z points into the robot)")
        row = QHBoxLayout()
        row.addWidget(self.datum, 1)
        b = QPushButton("On flange")
        b.setToolTip("Snap the tool so this coordinate system sits on the robot flange.")
        b.clicked.connect(
            lambda: self._ui(lambda: self.snap_tool(self.datum.currentText(), self.flip.isChecked()))
        )
        row.addWidget(b)
        b = QPushButton("TCP here")
        b.setToolTip("Put the tool centre point on this coordinate system.")
        b.clicked.connect(lambda: self._ui(lambda: self.set_tcp(self.datum.currentText())))
        row.addWidget(b)
        f.addRow("STEP datum", row)
        f.addRow(self.flip)
        lay.addWidget(g)
        from app.tool_shape import ToolShape

        self.tool_shape = ToolShape(window)  # GitHub #8: in every mode
        lay.addWidget(self.tool_shape)

        g = QGroupBox("Stay-out and reduced-speed zones")
        v = QVBoxLayout(g)
        self.stayouts = QListWidget()
        self.stayouts.currentRowChanged.connect(self._zone_selected)
        v.addWidget(self.stayouts)
        row = QHBoxLayout()
        b = QPushButton("Add box")
        b.setToolTip("A box nothing may enter (robot, tool, carrier).")
        b.clicked.connect(lambda: self._ui(self.add_stayout))
        row.addWidget(b)
        b = QPushButton("Add cylinder")
        b.setToolTip("A cylinder nothing may enter, e.g. around a column.")
        b.clicked.connect(lambda: self._ui(lambda: self.add_stayout("cylinder")))
        row.addWidget(b)
        b = QPushButton("Add speed zone")
        b.setToolTip("A box where the robot moves slower (never an obstacle); the cycle time counts it.")
        b.clicked.connect(lambda: self._ui(self.add_speed_zone))
        row.addWidget(b)
        b = QPushButton("Delete")
        b.clicked.connect(lambda: self._ui(lambda: self.delete_stayout(self.stayouts.currentRow())))
        row.addWidget(b)
        v.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Speed in the zone"))
        self.zone_speed = QDoubleSpinBox()
        self.zone_speed.setRange(1, 100)
        self.zone_speed.setSuffix(" %")
        self.zone_speed.setKeyboardTracking(False)
        self.zone_speed.setEnabled(False)
        self.zone_speed.valueChanged.connect(
            lambda val: None if self._loading else self.set_speed_pct(self.stayouts.currentRow(), val)
        )
        row.addWidget(self.zone_speed)
        v.addLayout(row)
        from app.zone_editor import ZoneEditor

        # GitHub #16: the selected zone's name, shape and sizes (also in its Properties window)
        self.zone_editor = ZoneEditor(lambda: self.doc, window.undo_stack, window.say)
        v.addWidget(self.zone_editor)
        lay.addWidget(g)
        lay.addStretch(1)

    # --- helpers ----------------------------------------------------------------------------

    @property
    def doc(self):
        return self.w.doc

    def _ui(self, fn) -> None:
        if self.doc is None:
            self.w.new_document()
        fn()

    def _push(self, cmd) -> bool:
        try:
            self.doc.validate(
                cmd.new if isinstance(cmd.new, dict) and hasattr(cmd, "items") else {cmd.item: cmd.new}
            )
        except ValueError as e:
            self.w.say(f"Not changed: {e}")
            self.refresh()
            return False
        self.w.undo_stack.push(QtCommand(cmd))
        return True

    def dofs(self):
        return dof_list(self.doc.get("axis"), self.doc.get("system"))

    def _base_pose_on(self, base) -> Pose:
        """The robot base on the carriage, the axes mid-travel."""
        from core.carrier import Carrier

        c = Carrier(base)
        mid = {n: float((lo + hi) / 2) for n, (lo, hi) in zip(c.dofs, c.bounds, strict=True)}
        return matrix_to_pose(c.T_world_base(mid))

    # --- robot and mount --------------------------------------------------------------------

    def _robot_chosen(self) -> None:
        name = self.robot.currentData()
        if name == "__urdf__":
            return  # the imported robot is already the project's
        self.set_robot(name)

    def _import_robot_dialog(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Import robot", "", "Robot (*.urdf *.zip);;All files (*)")
        if f:
            self._ui(lambda: self.import_robot(Path(f)))

    def import_robot(self, path: Path) -> bool:
        from doc.robot_import import import_robot

        old = self.doc.get("robot")
        root = (
            self.doc.folder if self.doc.folder is not None else Path(tempfile.mkdtemp(prefix="rso2_robot_"))
        )
        try:
            item = import_robot(Path(path), root, old.base_pose if old is not None else None)
        except ValueError as e:
            self.w.say(str(e))
            return False
        ok = self._push(SetItem(self.doc, "robot", item, f"Import robot {Path(path).name}"))
        if ok:
            r = self.doc.robot_model()
            self.w.say(f"Robot imported: {r.nq} joints, flange {item.flange_link}.")
        return ok

    def set_robot(self, name: str | None) -> bool:
        if name is None:
            return self._push(SetItem(self.doc, "robot", None, "Remove robot"))
        from core.robot import load_spec

        spec = load_spec(name)
        old = self.doc.get("robot")
        base = self.doc.get("axis")
        if base.mode == "movable":
            pose = old.base_pose if old is not None else self._base_pose_on(base)
        else:
            pose = old.base_pose if old is not None else Pose()
        robot = Robot(name=name, flange_link=spec.flange_link, ik=spec.ik, base_pose=pose)
        return self._push(SetItem(self.doc, "robot", robot, f"Robot {name}"))

    def set_mount(self, kind: str, height: float = 0.7, angle_deg: float = 0.0) -> bool:
        """A robot without an external axis: on the floor, a wall, the ceiling (``height`` up), an
        angled plate or a pedestal of ``height``."""
        old = self.doc.get("robot")
        x, y = old.base_pose.xyz[:2] if old is not None else (0.0, 0.0)
        yaw = float(np.degrees(old.base_pose.rpy[2])) if old is not None else 0.0
        if kind == "pedestal":
            pose = robot_pose("pedestal", (x, y, 0.0), yaw, height=height)
            base, system = make_base("pedestal", height=height), SystemSettings(kind="pedestal")
        else:
            z = height if kind in ("wall", "ceiling") else 0.0
            pose = robot_pose(kind, (x, y, z), yaw, angle_deg)
            base, system = make_base("static"), SystemSettings(kind="static")
        values = {"axis": base, "system": system}
        if old is not None:
            values["robot"] = old.model_copy(
                update={"base_pose": pose, "mount": "custom" if kind in ("angled", "pedestal") else kind}
            )
        return self._push(SetItems(self.doc, values, f"Mount: {MOUNT_LABELS[kind]}"))

    # --- system -------------------------------------------------------------------------------

    def set_system(self, kind: str) -> bool:
        if kind in ("static", "pedestal"):
            return self.set_mount("floor" if kind == "static" else "pedestal")
        old = self.doc.get("system")
        base = make_base(kind)
        system = SystemSettings(kind=kind, drive=old.drive, lift=old.lift)
        values = {"axis": base, "system": system}
        robot = self.doc.get("robot")
        if robot is not None:
            values["robot"] = robot.model_copy(
                update={"base_pose": self._base_pose_on(base), "mount": "floor"}
            )
        return self._push(SetItems(self.doc, values, f"System: {SYSTEM_LABELS[kind]}"))

    def set_dof_range(self, name: str, lo: float, hi: float) -> bool:
        """Range of axis ``name`` in m (heading in deg)."""
        try:
            base, system = set_range(self.doc.get("axis"), self.doc.get("system"), name, lo, hi)
        except ValueError as e:
            self.w.say(f"Not changed: {e}")
            self.refresh()
            return False
        values = {"axis": base, "system": system}
        robot = self.doc.get("robot")
        if (
            robot is not None and base.mode == "movable"
        ):  # keep the robot on the carriage, inside the new range
            from core.carrier import Carrier

            c = Carrier(base)
            v = c.values_for_base(pose_to_matrix(robot.base_pose))
            values["robot"] = robot.model_copy(
                update={"base_pose": matrix_to_pose(c.T_world_base(c.clip(v)))}
            )
        return self._push(SetItems(self.doc, values, f"Range of {name}"))

    def set_when(self, name: str, when: str) -> bool:
        try:
            s = system_set_when(self.doc.get("system"), name, when)
        except ValueError as e:
            self.w.say(f"Not changed: {e}")
            self.refresh()
            return False
        return self._push(SetItem(self.doc, "system", s, f"{name}: {WHEN_LABELS[when].lower()}"))

    # --- mobile: side facing the part and standoff (GitHub #5) --------------------------------

    def _contour_box(self):
        from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QGridLayout, QLabel

        from doc.mobile_side import PART_SIDES, ROBOT_SIDES

        g = QGroupBox("Mobile base: side and standoff")
        g.setToolTip(
            "Tick the robot sides that may face the part: the planner then stops the base along the "
            "part's edge, that side parallel to it, at a gap within the standoff range. None ticked: "
            "the base may stand anywhere, at any heading."
        )
        grid = QGridLayout(g)
        grid.addWidget(QLabel("Robot side facing the part"), 0, 0, 1, 4)
        self.robot_side = {}
        for i, s in enumerate(ROBOT_SIDES):
            c = QCheckBox(s)
            c.toggled.connect(lambda _on: self._contour_changed())
            grid.addWidget(c, 1, i)
            self.robot_side[s] = c
        grid.addWidget(QLabel("Part sides to work from (none: all)"), 2, 0, 1, 4)
        self.part_side = {}
        for i, s in enumerate(PART_SIDES):
            c = QCheckBox(s)
            c.toggled.connect(lambda _on: self._contour_changed())
            grid.addWidget(c, 3, i)
            self.part_side[s] = c
        grid.addWidget(QLabel("Standoff (base to part)"), 4, 0, 1, 2)
        self.standoff_min, self.standoff_max = QDoubleSpinBox(), QDoubleSpinBox()
        for sp, tip in ((self.standoff_min, "smallest"), (self.standoff_max, "largest")):
            sp.setRange(0, 10000)
            sp.setDecimals(0)
            sp.setSingleStep(50)
            sp.setSuffix(" mm")
            sp.setToolTip(f"The {tip} gap between the base outline and the part outline (top view).")
            sp.editingFinished.connect(self._contour_changed)
        self.standoff_min.setValue(300)
        self.standoff_max.setValue(600)
        grid.addWidget(self.standoff_min, 4, 2)
        grid.addWidget(self.standoff_max, 4, 3)
        g.setVisible(False)
        self.contour_box = g
        return g

    def _contour_changed(self) -> None:
        if self._loading:
            return
        self._ui(
            lambda: self.set_contour(
                [s for s, c in self.robot_side.items() if c.isChecked()],
                [s for s, c in self.part_side.items() if c.isChecked()],
                self.standoff_min.value() / 1000,
                self.standoff_max.value() / 1000,
            )
        )

    def set_contour(self, sides, part_sides, lo_m: float, hi_m: float) -> bool:
        """Robot sides facing the part, part sides to work from, standoff range (one undo step)."""
        from doc.mobile_side import set_contour

        base = self.doc.get("axis")
        new = set_contour(base, sides, part_sides, lo_m, max(lo_m, hi_m))
        if new == base:
            return False
        return self._push(SetItem(self.doc, "axis", new, "Mobile side and standoff"))

    def _show_contour(self) -> None:
        from doc.mobile_side import contour_of

        s = self.doc.get("system")
        self.contour_box.setVisible(s.kind in MOBILE)
        sides, part_sides, lo, hi = contour_of(self.doc.get("axis"))
        for k, c in self.robot_side.items():
            c.setChecked(k in sides)
        for k, c in self.part_side.items():
            c.setChecked(k in part_sides)
        if lo is not None:
            self.standoff_min.setValue(lo * 1000)
            self.standoff_max.setValue((hi if hi is not None else lo) * 1000)

    def set_drive(self, drive: str) -> bool:
        s = self.doc.get("system").model_copy(update={"drive": drive})
        return self._push(SetItem(self.doc, "system", s, f"Drive: {drive}"))

    def _cell_changed(self, row: int, col: int) -> None:
        if self._loading or col not in (1, 2):
            return
        d = self.dofs()[row]
        try:
            lo, hi = (float(self.table.item(row, c).text()) for c in (1, 2))
        except ValueError:
            self.w.say("Type a number.")
            self.refresh()
            return
        k = 1.0 if d.kind == "rotary" else 1000.0
        self.set_dof_range(d.name, lo / k, hi / k)

    # --- tool -------------------------------------------------------------------------------

    def set_tool(self, name: str | None) -> bool:
        if name is None:
            return self._push(SetItem(self.doc, "tool", None, "Remove tool"))
        from core.tool import load_tool

        return self._push(SetItem(self.doc, "tool", load_tool(name), f"Tool {name}"))

    def _import_dialog(self) -> None:
        f, _ = QFileDialog.getOpenFileName(
            self, "Import tool", "", "Tool (*.step *.stp *.stl);;All files (*)"
        )
        if f:
            self._ui(lambda: self.import_tool(Path(f)))

    def import_tool(self, path: Path) -> bool:
        from core.tool_import import ToolImportError, import_mesh_tool, mesh_tool_ee

        path = Path(path)
        root = self.doc.folder if self.doc.folder is not None else Path(tempfile.mkdtemp(prefix="rso2_tool_"))
        dest = root / "assets" / "tools" / path.stem
        try:
            urdf, datums = import_mesh_tool(path.name, path.read_bytes(), dest, path.stem)
        except (ToolImportError, OSError) as e:
            self.w.say(f"Cannot import the tool: {e}")
            return False
        ee = mesh_tool_ee(path.stem, str(urdf.resolve()))
        ok = self._push(SetItem(self.doc, "tool", ee, f"Import tool {path.name}"))
        self.refresh()
        if ok and datums:
            self.w.say(f"{path.name}: {len(datums)} coordinate system(s); pick the one for the flange.")
        return ok

    def datum_names(self) -> list[str]:
        """The STEP coordinate systems of the current tool (saved beside its URDF on import)."""
        from core.tool_import import load_datums

        ee = self.doc.get("tool") if self.doc is not None else None
        key = ee.urdf if ee is not None else None
        if key != self._datums_of:
            self._datums = load_datums(self.doc.resolve(key)) if key else []
            self._datums_of = key
        return [d.name for d in self._datums]

    def _datum(self, name: str):
        self.datum_names()
        return next((d for d in self._datums if d.name == name), None)

    def snap_tool(self, datum: str, flip: bool = False) -> bool:
        ee, d = self.doc.get("tool"), self._datum(datum)
        if ee is None or d is None:
            self.w.say("Import a STEP tool with coordinate systems first.")
            return False
        return self._push(SetItem(self.doc, "tool", tool_on_datum(ee, d.T, flip), f"{datum} on the flange"))

    def set_tcp(self, datum: str) -> bool:
        ee, d = self.doc.get("tool"), self._datum(datum)
        if ee is None or d is None:
            self.w.say("Import a STEP tool with coordinate systems first.")
            return False
        T = d.T
        tcps = [ee.tcps[0].model_copy(update={"T_head_tcp": matrix_to_pose(T)}), *ee.tcps[1:]]
        return self._push(SetItem(self.doc, "tool", ee.model_copy(update={"tcps": tcps}), f"TCP on {datum}"))

    # --- stay-outs ------------------------------------------------------------------------------

    def add_stayout(self, shape: str = "box") -> int:
        from doc.zones import new_zone

        cur = list(self.doc.get("stayouts"))
        self._push(SetItem(self.doc, "stayouts", [*cur, new_zone(cur, shape)], f"Add stay-out {shape}"))
        self.stayouts.setCurrentRow(len(cur))
        return len(cur)

    def add_speed_zone(self) -> int:
        from doc.safety import new_speed_zone

        cur = list(self.doc.get("stayouts"))
        self._push(SetItem(self.doc, "stayouts", [*cur, new_speed_zone(cur)], "Add reduced-speed zone"))
        self.stayouts.setCurrentRow(len(cur))
        return len(cur)

    def set_speed_pct(self, i: int, pct: float) -> bool:
        cur = list(self.doc.get("stayouts"))
        if not 0 <= i < len(cur) or cur[i].speed_pct is None or cur[i].speed_pct == pct:
            return False
        cur[i] = cur[i].model_copy(update={"speed_pct": float(pct)})
        return self._push(SetItem(self.doc, "stayouts", cur, f"{cur[i].name}: {pct:g} % speed"))

    def _zone_selected(self, i: int) -> None:
        cur = self.doc.get("stayouts") if self.doc is not None else []
        z = cur[i] if 0 <= i < len(cur) else None
        on = z is not None and z.speed_pct is not None
        self.zone_speed.setEnabled(on)
        self.zone_editor.set_index(i if z is not None else None)
        if on:
            self._loading = True
            try:
                self.zone_speed.setValue(z.speed_pct)
            finally:
                self._loading = False

    def delete_stayout(self, i: int) -> bool:
        cur = list(self.doc.get("stayouts"))
        if not 0 <= i < len(cur):
            return False
        return self._push(
            SetItem(self.doc, "stayouts", cur[:i] + cur[i + 1 :], f"Delete {cur[i].name or 'stay-out'}")
        )

    # --- view -------------------------------------------------------------------------------

    def reload_tools(self) -> None:
        """Refill the tool list from the library (after a save)."""
        from core.tool import list_tools

        cur = self.tool.currentData()
        self.tool.clear()
        self.tool.addItem("(none)", None)
        for name in list_tools():
            self.tool.addItem(name, name)
        self.tool.setCurrentIndex(max(self.tool.findData(cur), 0))

    def refresh(self) -> None:
        doc = self.doc
        if doc is None:
            return
        self.robot_settings.refresh()
        self.tool_shape.refresh()
        self._loading = True
        try:
            r = doc.get("robot")
            k = self.robot.findData("__urdf__")
            if k >= 0:
                self.robot.removeItem(k)
            if r is not None and r.name is None and r.urdf:
                self.robot.addItem(f"(URDF: {Path(r.urdf).stem})", "__urdf__")
                self.robot.setCurrentIndex(self.robot.count() - 1)
            else:
                self.robot.setCurrentIndex(max(self.robot.findData(r.name if r else None), 0))
            s = doc.get("system")
            self.system.setCurrentIndex(max(self.system.findData(s.kind), 0))
            self.drive.setCurrentIndex(max(self.drive.findData(s.drive), 0))
            self.drive.setEnabled(s.kind in MOBILE)
            self._show_contour()
            dofs = self.dofs()
            self.table.setRowCount(len(dofs))
            for i, d in enumerate(dofs):
                k = 1.0 if d.kind == "rotary" else 1000.0
                name = QTableWidgetItem(d.label)
                name.setFlags(name.flags() & ~name.flags().ItemIsEditable)
                self.table.setItem(i, 0, name)
                self.table.setItem(i, 1, QTableWidgetItem(f"{d.lo * k:g}"))
                self.table.setItem(i, 2, QTableWidgetItem(f"{d.hi * k:g}"))
                when = QComboBox()
                opts = WHEN if d.name not in ("lift",) else ("station", "motion")
                for wv in opts if d.editable_when else (d.when,):
                    when.addItem(WHEN_LABELS[wv], wv)
                when.setCurrentIndex(max(when.findData(d.when), 0))
                when.activated.connect(lambda _i, n=d.name, cb=when: self.set_when(n, cb.currentData()))
                self.table.setCellWidget(i, 3, when)
            self.table.resizeColumnsToContents()
            ee = doc.get("tool")
            if ee is not None and ee.tool:
                self.tool.setCurrentIndex(max(self.tool.findData(Path(ee.tool).stem), 0))
            elif ee is None:
                self.tool.setCurrentIndex(0)
            self.datum.clear()
            self.datum.addItems(self.datum_names() if ee is not None else [])
            row = self.stayouts.currentRow()
            self.stayouts.blockSignals(True)
            self.stayouts.clear()
            from doc.safety import label

            for p in doc.get("stayouts"):
                self.stayouts.addItem(label(p))
            self.stayouts.setCurrentRow(row if row < self.stayouts.count() else -1)  # keep the selection
            self.stayouts.blockSignals(False)
            self._zone_selected(self.stayouts.currentRow())
        finally:
            self._loading = False
