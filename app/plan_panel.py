"""The Plan panel (design phase 5): one planner with presets, run in a worker thread; its plans
become the project's results (one undo step) and a chosen plan is shown with its stations
coloured (neighbouring stations never alike).
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.undo import QtCommand
from doc.colors import station_colors, unreached_color
from doc.commands import SetItem, SetItems
from doc.plan import LABELS, PRESETS, PlanRequest, edge_check, why_not
from doc.plan_fixed import current_z, plan_with_z, z_values
from doc.system import apply_z

# cost weights (core.schema.Weights): label, what a higher value does
COSTS = {
    "unreached": ("Unreached point", "Penalty per point not reached; keep it far above the others."),
    "stations": ("Extra stop", "Cost per stop: higher gives fewer stops, each covering more."),
    "travel": ("Carrier travel", "Per metre the carrier moves between stops: higher keeps stops close."),
    "L": ("Tool length", "Per metre of tool extension (tool sizing): higher prefers a shorter tool."),
    "manip": ("Poor dexterity", "Penalty for poses near singularities: higher keeps the arm well inside."),
    "clearance": ("Small clearance", "Penalty for poses close to collisions: higher keeps more room."),
    "limits": ("Near joint limits", "Penalty for joints close to their limits."),
    "standoff": ("Carrier too close", "Penalty when the carrier is nearer the part than preferred."),
    "group": ("Arm configuration change", "Per extra arm configuration (elbow / wrist flip) at a stop."),
    "motion": ("Joint motion", "Mean largest joint move between neighbouring points: smoother paths."),
    "wrist_flip": ("Wrist flip", "Per wrist jump over 180 deg inside one configuration."),
    "cycle": ("Cycle time", "Per minute of estimated cycle time (0: time not counted)."),
    "wrap": ("Joint 6 wrap", "Per 90 deg the last joint turns beyond its limit (cable wrap)."),
}


class _Worker(QThread):
    progress = Signal(str, float)
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn, self.cancel = fn, False

    def run(self) -> None:
        try:
            out = self.fn(lambda m, f: self.progress.emit(m, float(f)), lambda: self.cancel)
        except Exception as e:  # noqa: BLE001 - shown to the user, the app keeps running
            self.failed.emit(f"{type(e).__name__}: {e}")
            return
        self.finished_ok.emit(out)


def changer_job(doc, req, progress, cancelled):
    """A tool changer plan as a PlanOutcome: its tool parts are the plans (doc.changer)."""
    import time

    from doc.changer import plan_with_changer
    from doc.plan import PlanOutcome

    t0 = time.time()
    co = plan_with_changer(doc, req, progress, cancelled)
    out = PlanOutcome([(s, r) for _n, s, r in co.parts], co.status, time.time() - t0)
    cyc = f"; cycle {co.cycle_s:.0f} s" if co.cycle_s else ""
    out.note = f"Tool changer plan: {co.status}{cyc}, cost {co.cost:.2f}"
    return out


OVERLAYS = {  # model tree row -> the check box holding its state
    "overlay/cov": "show_cov",
    "overlay/markers": "show_markers",
    "overlay/ghosts": "show_ghosts",
    "overlay/envelope": "show_envelope",
    "overlay/base_map": "show_base_map",
}
ADVANCED_OVERLAYS = ("overlay/envelope", "overlay/base_map")
TOOL_METHODS = {
    "tool_keep": "Tool design: tool only (keep the plan's stops)",
    "tool_joint": "Tool design: tool and stops together",
}
COST_BASED = ("quick", "thorough", "tool_keep", "tool_joint")  # the methods the costs steer
TIPS = {
    "quick": "Cost based without refinement: the cheapest cover of the targets, fast.",
    "thorough": "Cost based: the stops refined and grouped into arm-configuration zones for the "
    "lowest overall cost (the Costs below).",
    "rules": "No costs: the fewest stops (or arm-configuration groups) that meet the rules ticked below.",
    "check": "Checks the targets from where the robot base is now; nothing is moved.",
    "tool_keep": "Changes only the tool's shape (within Setup ▸ Tool shape) for the stops of the "
    "plan chosen in the list below; the stops stay where they are.",
    "tool_joint": "Changes the tool's shape and plans the stops with it, for the lowest overall cost.",
}


class PlanPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self._worker = None
        self.point_results: dict[str, dict] = {}  # plan key -> {point id: PointResult} (not saved)
        self.edges: dict[str, object] = {}
        lay = QVBoxLayout(self)
        g = QGroupBox("Planner")
        f = QFormLayout(g)
        self.preset = QComboBox()  # the optimizer (station planners and tool design)
        for p in PRESETS:
            self.preset.addItem(LABELS[p], p)
        for k, label in TOOL_METHODS.items():
            self.preset.addItem(label, k)
        for i in range(self.preset.count()):
            self.preset.setItemData(i, TIPS[self.preset.itemData(i)], 3)  # tooltip role
        self.preset.setCurrentIndex(self.preset.findData("thorough"))
        self.preset.currentIndexChanged.connect(lambda _i: self._method_changed())
        f.addRow("Optimizer", self.preset)
        self.max_stations = QSpinBox()
        self.max_stations.setRange(1, 40)
        self.max_stations.setValue(4)
        self.max_stations.setToolTip("Most stations (stops) a plan may use; a fixed base always has one.")
        self.max_stations.valueChanged.connect(self.set_max_stations)  # GitHub #12: saved, not reset
        f.addRow("Max stations", self.max_stations)
        self.adaptive = QCheckBox("Adaptive length")
        self.adaptive.setToolTip(
            "Rail / gantry: before planning, lengthen the axis so the carriage can stand over every "
            "target. Off: the axis keeps its length and the plan says how many points it leaves out."
        )
        self.adaptive.toggled.connect(self.set_adaptive)
        f.addRow(self.adaptive)
        self.edge = QCheckBox("Check edge points of the best plan")
        self.edge.setToolTip("Also checks points between the targets where stations and zones meet.")
        f.addRow(self.edge)
        self.z_note = QLabel()
        self.z_note.setWordWrap(True)
        f.addRow(self.z_note)
        self.adv_holder = QWidget()  # shown for the cost-based station planners
        hl = QVBoxLayout(self.adv_holder)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(self._advanced_box(window))
        f.addRow(self.adv_holder)
        f.addRow(self._rules_box())
        from app.joint_pref_box import JointPrefBox

        self.joint_pref = JointPrefBox(window)  # the project's arm configuration preference
        f.addRow(self.joint_pref)
        from app.tool_opt_panel import ToolOptPanel

        self.tool_opt = ToolOptPanel(window, self)
        self.tool_opt.btn.setVisible(False)  # the Plan button runs it
        f.addRow(self.tool_opt)
        row = QHBoxLayout()
        self.run_btn = QPushButton("Plan")
        self.run_btn.clicked.connect(lambda: self.run())
        self.stop_btn = QPushButton("Cancel")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.cancel)
        row.addWidget(self.run_btn)
        row.addWidget(self.stop_btn)
        f.addRow(row)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        f.addRow(self.bar)
        self.status = QLabel()
        self.status.setWordWrap(True)
        f.addRow(self.status)
        lay.addWidget(g)
        self._costs_box(lay)
        sg = self.show_group = QGroupBox("Show on the part")  # state only: shown in the model tree
        sf = QVBoxLayout(sg)
        self.show_cov = QCheckBox("Coverage of each stop")
        self.show_cov.setToolTip(
            "Paints the part in each stop's colour: the tool's stripe along the built paths (Paths "
            "panel), else the area nearest each stop's targets. Another shade = another arm configuration."
        )
        self.show_cov.toggled.connect(lambda _: self._overlays())
        sf.addWidget(self.show_cov)
        self.show_markers = QCheckBox("Stop markers (numbered, on the floor)")
        self.show_markers.toggled.connect(lambda _: self._overlays())
        sf.addWidget(self.show_markers)
        self.show_ghosts = QCheckBox("Robot ghosts at every stop")
        self.show_ghosts.setToolTip(
            "See-through robot, tool and carriage at each stop, in the stop's colour."
        )
        self.show_ghosts.toggled.connect(lambda _: self._overlays())
        sf.addWidget(self.show_ghosts)
        from doc.heatmap import SCORES

        self.score_by = QComboBox()
        self.score_by.addItem("Stops (coverage)", "stop")
        for k, (label, unit, _lo, _hi) in SCORES.items():
            self.score_by.addItem(f"{label} ({unit})", k)
        self.score_by.setToolTip(
            "What the part is painted by when the coverage box is ticked: each stop's colour, or a "
            "score of the shown plan's points (red = poor, green = good)."
        )
        self.score_by.currentIndexChanged.connect(lambda _i: self._overlays())
        row = QHBoxLayout()
        row.addWidget(QLabel("Paint the part by"))
        row.addWidget(self.score_by, 1)
        box = QWidget()
        box.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        sf.addWidget(window.advanced_only(box))
        self.show_base_map = QCheckBox("Base placement map (floor)")
        self.show_base_map.setToolTip(
            "Colours the floor by how many targets a robot standing there could reach (reachability "
            "map, no collisions); the blue disc is the best position."
        )
        self.show_base_map.toggled.connect(lambda on: self.base_map() if on else self.w.view.show_floor_map())
        sf.addWidget(window.advanced_only(self.show_base_map))
        self.show_envelope = QCheckBox("Reach envelope at each stop")
        self.show_envelope.setToolTip(
            "A see-through sphere per stop: the robot's reach plus the tool. A layout aid, not a "
            "safety assessment (the risk assessment decides the guarding)."
        )
        self.show_envelope.toggled.connect(lambda _: self._overlays())
        sf.addWidget(window.advanced_only(self.show_envelope))
        lay.addWidget(sg)
        sg.setHidden(True)  # review round 2026-12-02: the overlays are switched in the model tree
        for k, attr in OVERLAYS.items():
            getattr(self, attr).toggled.connect(lambda on, k=k: self._overlay_toggled(k, on))
        from app.frame_search import FrameSearch

        self.frames = FrameSearch(window, self)
        self.frame_btn, self.frame_table = self.frames.btn, self.frames.table
        lay.addWidget(self.frames)
        from app.tolerance_box import ToleranceBox

        self.tolerance = window.advanced_only(ToleranceBox(window, self))
        lay.addWidget(self.tolerance)
        self._shown: tuple | None = None  # (plan index, stop colours)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Plan", "Stations", "Cost", "Reached"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.itemSelectionChanged.connect(self._selected)
        lay.addWidget(self.table, 1)
        self._method_changed()

    def _costs_box(self, lay) -> None:
        from PySide6.QtWidgets import QDoubleSpinBox, QToolButton, QWidget

        from core.schema import Weights

        self.costs_btn = QToolButton()
        self.costs_btn.setText("Costs (what the planner trades off)")
        self.costs_btn.setCheckable(True)
        self.costs_btn.setToolButtonStyle(self.costs_btn.toolButtonStyle().ToolButtonTextBesideIcon)
        lay.addWidget(self.costs_btn)
        box = QWidget()
        f = QFormLayout(box)
        self.costs: dict = {}
        for name in Weights.model_fields:
            label, tip = COSTS.get(name, (name, name))
            s = QDoubleSpinBox()
            s.setRange(0.0, 100000.0)
            s.setDecimals(2)
            s.setSingleStep(0.1)
            s.setKeyboardTracking(False)
            s.setToolTip(tip)
            s.valueChanged.connect(lambda v, n=name: None if self._loading_costs else self.set_weight(n, v))
            f.addRow(label, s)
            self.costs[name] = s
        b = QPushButton("Reset to defaults")
        b.clicked.connect(self.reset_weights)
        f.addRow(b)
        box.setVisible(False)
        self.costs_btn.toggled.connect(box.setVisible)
        self.costs_box = box
        lay.addWidget(box)
        self._loading_costs = False

    def _load_costs(self) -> None:
        w = self.doc.get("optimizer").weights
        self._loading_costs = True
        try:
            for k, s in self.costs.items():
                s.setValue(float(getattr(w, k)))
        finally:
            self._loading_costs = False

    def _push_weights(self, weights, text: str) -> bool:
        doc = self.doc
        if doc is None:
            return False
        opt = doc.get("optimizer")
        if weights == opt.weights:
            return False
        new = opt.model_copy(update={"weights": weights})
        try:
            doc.validate({"optimizer": new})
        except ValueError as e:
            self.w.say(f"Not changed: {e}")
            self._load_costs()
            return False
        self.w.undo_stack.push(QtCommand(SetItem(doc, "optimizer", new, text)))
        return True

    def set_adaptive(self, on: bool) -> bool:
        doc = self.doc
        if doc is None or doc.get("system").adaptive_length == bool(on):
            return False
        s = doc.get("system").model_copy(update={"adaptive_length": bool(on)})
        text = "Adaptive length on" if on else "Adaptive length off"
        self.w.undo_stack.push(QtCommand(SetItem(doc, "system", s, text)))
        return True

    def _adapt_axis(self) -> None:
        """Adaptive length: lengthen the rail / gantry to the part first (its own undo step)."""
        from doc.axis_length import adapted, describe

        new = adapted(self.doc)
        if new is None:
            return
        base, system = new
        values = {"axis": base, "system": system}
        robot = self.doc.get("robot")
        if robot is not None:
            from core.carrier import Carrier
            from core.transforms import matrix_to_pose, pose_to_matrix

            c = Carrier(base)
            v = c.clip(c.values_for_base(pose_to_matrix(robot.base_pose)))
            values["robot"] = robot.model_copy(update={"base_pose": matrix_to_pose(c.T_world_base(v))})
        text = f"Adaptive length: {describe(base)}"
        self.w.undo_stack.push(QtCommand(SetItems(self.doc, values, text)))
        self.w.say(f"{text} (lengthened to reach the part).")

    def set_max_stations(self, n: int) -> bool:
        """Max stations is a project setting (one undo step; spinning the box merges into one)."""
        doc = self.doc
        if doc is None:
            return False
        opt = doc.get("optimizer")
        if int(n) == opt.max_stations:
            return False
        new = opt.model_copy(update={"max_stations": int(n)})
        self.w.undo_stack.push(
            QtCommand(SetItem(doc, "optimizer", new, f"Max stations {int(n)}", merge="max-stations"))
        )
        return True

    def set_weight(self, name: str, value: float) -> bool:
        """One cost weight (one undo step); plans made before are then out of date."""
        w = self.doc.get("optimizer").weights
        label = COSTS.get(name, (name,))[0]
        return self._push_weights(w.model_copy(update={name: float(value)}), f"Cost: {label} {value:g}")

    def reset_weights(self) -> bool:
        from core.schema import Weights

        return self._push_weights(Weights(), "Costs: defaults")

    @property
    def doc(self):
        return self.w.doc

    def find_frames(self, block: bool = False, settings=None) -> bool:
        return self.frames.run(block, settings)

    def use_frame(self, i: int) -> bool:
        return self.frames.use(i)

    def refresh(self) -> None:
        doc = self.doc
        if hasattr(self, "frames"):
            self.frames.update_state()
        if hasattr(self, "tool_opt"):
            self.tool_opt.update_state()
        if doc is None:
            return
        self.max_stations.blockSignals(True)
        self.max_stations.setValue(doc.get("optimizer").max_stations)
        self.max_stations.blockSignals(False)
        from doc.axis_length import AXES

        s = doc.get("system")
        self.adaptive.blockSignals(True)
        self.adaptive.setChecked(s.adaptive_length)
        self.adaptive.blockSignals(False)
        self.adaptive.setVisible(s.kind in AXES and doc.get("axis").mode == "movable")
        self._load_costs()
        zs = z_values(doc)
        self.z_note.setText(
            f"Mount height searched over {len(zs)} levels, {zs[0] * 1000:.0f} to {zs[-1] * 1000:.0f} mm."
            if len(zs) > 1
            else ""
        )
        self.table.blockSignals(True)
        sols = doc.get("results")
        self.table.setRowCount(len(sols))
        n = len(doc.get("targets").points)
        for i, s in enumerate(sols):
            reached = len(s.assignment)
            for c, text in enumerate((s.label, str(len(s.stations)), f"{s.cost:.3f}", f"{reached}/{n}")):
                self.table.setItem(i, c, QTableWidgetItem(text))
        self.table.resizeColumnsToContents()
        self.table.blockSignals(False)

    # --- running ------------------------------------------------------------------------------

    def _advanced_box(self, window):
        """v1's station planner options, shown in Advanced mode only."""
        from PySide6.QtWidgets import QDoubleSpinBox

        from opt.methods import METHODS

        self.adv = QGroupBox("Advanced planner settings")
        f = QFormLayout(self.adv)

        def combo(slot):
            c = QComboBox()
            for m in METHODS[slot]:
                c.addItem(m.name, m.key)
                c.setItemData(c.count() - 1, m.short, 3)
            return c

        self.refine = combo("station_refine")
        self.refine.setToolTip("How each stop's position is fine-tuned after the first cover.")
        f.addRow("Refinement", self.refine)
        self.objective = combo("station_objective")
        self.objective.setToolTip(
            "Weighted: cheapest plan first. Pareto: the trade-off plans (stops, cycle, clearance). "
            "Robust: plans scored by their worst case under part / stop tolerance."
        )
        f.addRow("Objective", self.objective)
        self.step = QDoubleSpinBox()
        self.step.setRange(20, 1000)
        self.step.setValue(100)
        self.step.setSuffix(" mm")
        self.step.setToolTip("Spacing of the candidate base positions (smaller: finer, slower).")
        f.addRow("Candidate grid", self.step)
        self.zoning = QCheckBox("Group points into arm-configuration zones")
        self.zoning.setChecked(True)
        f.addRow(self.zoning)
        self.areas = QCheckBox("Each stop's points one connected area")
        self.areas.setChecked(True)
        f.addRow(self.areas)
        self.require_all = QCheckBox("Must reach every point")
        f.addRow(self.require_all)
        self.require_one = QCheckBox("Must keep one arm configuration per group")
        f.addRow(self.require_one)
        self.include_edges = QCheckBox("Include edge points in the optimization")
        self.include_edges.setToolTip(
            "Plans, checks the points between targets where stops meet, adds the ones not reached "
            "as targets and plans again, so the plan must reach them too."
        )
        f.addRow(self.include_edges)
        return window.advanced_only(self.adv)

    # --- the plans in the model tree ---------------------------------------------------------------

    def overlay_rows(self) -> list[tuple[str, str, bool]]:
        """(tree id, text, shown) of the show-on-part overlays (Advanced ones in Advanced mode)."""
        adv = bool(getattr(self.w, "advanced", False))
        return [
            (k, getattr(self, a).text(), getattr(self, a).isChecked())
            for k, a in OVERLAYS.items()
            if adv or k not in ADVANCED_OVERLAYS
        ]

    def set_overlay(self, item_id: str, on: bool) -> None:
        getattr(self, OVERLAYS[item_id]).setChecked(bool(on))

    def _overlay_toggled(self, item_id: str, on: bool) -> None:
        tree = getattr(self.w, "tree", None)
        it = None if tree is None else tree._items.get(item_id)
        if it is not None and (it.checkState(0) == Qt.CheckState.Checked) != on:
            tree.set_checked(item_id, on)

    def select_key(self, key: str) -> bool:
        """Select (and show) the plan ``key`` in the list."""
        sols = self.doc.get("results") if self.doc is not None else []
        i = next((i for i, s in enumerate(sols) if s.key == key), None)
        if i is None or i >= self.table.rowCount():
            return False
        self.table.selectRow(i)
        return True

    def tree_actions(self, item_id: str) -> list:
        """Right-click entries of a plan (build its paths, delete it) and of the coverage
        overlay (what it is coloured by)."""
        from PySide6.QtGui import QAction

        out = []
        if item_id.startswith("study/") and self.doc is not None:
            key = item_id.split("/", 1)[1]
            a = QAction("Build paths", self)
            a.triggered.connect(lambda: self.select_key(key) and self.w.paths.build())
            out.append(a)
            a = QAction("Delete plan", self)
            a.triggered.connect(lambda: self.delete_plan(key))
            out.append(a)
        elif item_id == "overlay/cov":
            for i in range(self.score_by.count()):
                a = QAction(f"Colour by: {self.score_by.itemText(i)}", self)
                a.setCheckable(True)
                a.setChecked(i == self.score_by.currentIndex())
                a.triggered.connect(lambda _=False, i=i: self._colour_by(i))
                out.append(a)
        return out

    def _colour_by(self, i: int) -> None:
        self.score_by.setCurrentIndex(i)
        self.show_cov.setChecked(True)

    def delete_plan(self, key: str) -> None:
        """Remove the plan ``key`` from the project (one undo step)."""
        sols = self.doc.get("results")
        keep = [s for s in sols if s.key != key]
        if len(keep) != len(sols):
            self.w.undo_stack.push(QtCommand(SetItem(self.doc, "results", keep, "Delete plan")))

    def _rules_box(self):
        """Rule based: which rules a plan must meet (2-4 are what reaching a point means)."""
        from PySide6.QtWidgets import QDoubleSpinBox

        from doc.plan import ALWAYS_RULES, RULES_OBJECTIVES
        from opt.rules_plan import RULES

        self.rules_box = QGroupBox("Rules")
        f = QFormLayout(self.rules_box)
        self.rule_checks: dict[int, QCheckBox] = {}
        for n, text in RULES.items():
            c = QCheckBox(f"{n}. {text[0].upper()}{text[1:]}")
            c.setChecked(True)
            if n in ALWAYS_RULES:
                c.setEnabled(False)
                c.setToolTip("Always checked: it is part of what reaching a point means.")
            f.addRow(c)
            self.rule_checks[n] = c
        self.rule_checks[1].setToolTip(
            "Off: a plan may leave points unreached (it still reaches what it can)."
        )
        self.rule_checks[5].setToolTip("Off: a group may switch arm configuration (wrist / elbow flips).")
        self.rule_checks[6].setToolTip("Off: poses close to a singularity are allowed.")
        self.rules_goal = QComboBox()
        self.rules_goal.addItems(list(RULES_OBJECTIVES))
        f.addRow("Goal", self.rules_goal)
        self.sing_pct = QDoubleSpinBox()
        self.sing_pct.setRange(0, 100)
        self.sing_pct.setValue(5)
        self.sing_pct.setSuffix(" %")
        self.sing_pct.setToolTip(
            "Rule 6: poses below this share of the robot's best manipulability are refused."
        )
        self.rule_checks[6].toggled.connect(self.sing_pct.setEnabled)
        f.addRow("Singularity limit", self.sing_pct)
        return self.rules_box

    def method(self) -> str:
        return self.preset.currentData()

    def _method_changed(self) -> None:
        """Only the settings the chosen optimizer uses are shown."""
        m = self.method()
        self.adv_holder.setVisible(m in ("quick", "thorough"))
        self.rules_box.setVisible(m == "rules")
        self.tool_opt.setVisible(m in TOOL_METHODS)
        cost = m in COST_BASED
        self.costs_btn.setVisible(cost)
        self.costs_box.setVisible(cost and self.costs_btn.isChecked())
        for wdg in (self.max_stations, self.max_label()):
            if wdg is not None:
                wdg.setVisible(m not in ("check", "tool_keep"))
        self.run_btn.setText("Optimize tool" if m in TOOL_METHODS else "Plan")
        self.preset.setToolTip(TIPS[m])

    def max_label(self):
        lay = self.max_stations.parentWidget().layout() if self.max_stations.parentWidget() else None
        return lay.labelForField(self.max_stations) if isinstance(lay, QFormLayout) else None

    def request(self) -> PlanRequest:
        if self.method() in TOOL_METHODS:
            raise ValueError("a tool design method has no station plan request")
        req = PlanRequest(preset=self.preset.currentData(), max_stations=self.max_stations.value())
        if req.preset == "rules":
            req.rules = tuple(n for n, c in self.rule_checks.items() if c.isChecked())
            req.rules_objective = self.rules_goal.currentText()
            req.sing_pct = self.sing_pct.value()
        if self.w.advanced:
            req.refine = self.refine.currentData()
            req.objective = self.objective.currentData()
            req.step_mm = self.step.value()
            req.zoning = self.zoning.isChecked()
            req.areas = self.areas.isChecked()
            req.require_all = self.require_all.isChecked()
            req.require_one_config = self.require_one.isChecked()
            req.include_edges = self.include_edges.isChecked()
        return req

    def run(self, block: bool = False) -> bool:
        doc = self.doc
        if self.method() in TOOL_METHODS:
            return self._run_tool(block)
        reason = why_not(doc) if doc is not None else "Open or make a project first."
        if reason:
            self.w.say(reason)
            self.status.setText(reason)
            return False
        mover = getattr(self.w, "mover", None)
        if mover is not None:
            mover.attach(None)  # GitHub #11: no move handle while a plan runs
        self._adapt_axis()
        req = self.request()
        check_edges = self.edge.isChecked()

        def job(progress, cancelled):
            if doc.get("changer").tools:  # several end effectors (design 7.7)
                return changer_job(doc, req, progress, cancelled)
            out = plan_with_z(doc, req, progress=progress, cancelled=cancelled)
            if req.include_edges and out.plans and not cancelled():
                from doc.plan import add_edge_targets, copy_with

                sol, res = out.plans[0]
                edge = edge_check(doc, sol, res, progress, cancelled)
                if edge.gaps and not cancelled():
                    t2 = add_edge_targets(doc, edge)
                    out = plan_with_z(copy_with(doc, targets=t2), req, progress=progress, cancelled=cancelled)
                    out.targets = t2
                    out.note = f"{len(edge.gaps)} edge point(s) added as targets and planned with."
            if check_edges and out.plans and not cancelled():
                sol, res = out.plans[0]
                out.edge = edge_check(doc, sol, res, progress, cancelled)
            return out

        self.w.busy("Planning...", 0.0, paint=True)
        if block:
            self._finished(job(self._progress, lambda: False))
            return True
        self._worker = _Worker(job)
        self._worker.progress.connect(self._progress)
        self._worker.finished_ok.connect(self._finished)
        self._worker.failed.connect(self._failed)
        self.run_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.status.setText("Planning…")
        self._worker.start()
        return True

    def _run_tool(self, block: bool) -> bool:
        """Tool design from the Optimizer list: tool only keeps the chosen plan's stops."""
        req = self.tool_opt.request()
        req.max_stations = self.max_stations.value()
        keep = None
        if self.method() == "tool_keep":
            sols = self.doc.get("results") if self.doc is not None else []
            if not sols:
                msg = "Tool only keeps the stops of a plan: run a station plan first."
                self.w.say(msg)
                self.status.setText(msg)
                return False
            rows = {i.row() for i in self.table.selectedItems()}
            keep = sols[min(rows)] if rows and min(rows) < len(sols) else sols[0]
            req.keep_stops = True
        return self.tool_opt.run(block, req, keep=keep)

    def cancel(self) -> None:
        if self._worker is not None:
            self._worker.cancel = True
            self.status.setText("Cancelling…")

    def _progress(self, msg: str, f: float) -> None:
        self.bar.setValue(int(1000 * max(0.0, min(1.0, f))))
        self.status.setText(msg)
        self.w.busy(f"Planning: {msg}", f)

    def _failed(self, msg: str) -> None:
        self._done()
        self.status.setText(f"Planning failed: {msg}")
        self.w.say(f"Planning failed: {msg}")

    def _done(self) -> None:
        self.run_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self._worker = None
        self.w.idle()

    def _finished(self, out) -> None:
        self._done()
        self.bar.setValue(1000)
        self.status.setText(f"{out.status} ({out.seconds:.1f} s)")
        if not out.plans:
            self.w.say(out.status)
            return
        doc = self.doc
        sols = [sol for sol, _res in out.plans]
        edge = getattr(out, "edge", None)
        if edge is not None:
            sols[0].breakdown = {**sols[0].breakdown, "edge gaps": float(len(edge.gaps))}
            self.edges[sols[0].key] = edge
        values: dict = {"results": sols}
        if getattr(out, "targets", None) is not None:  # edge points included as targets
            values["targets"] = out.targets
        z = sols[0].provenance.get("mount z") if sols[0].provenance else None
        if z is not None and abs(float(z) - current_z(doc)) > 1e-6:  # the best height becomes the cell's
            base, robot = apply_z(doc.get("axis"), doc.get("robot"), doc.get("system"), float(z))
            values = {**values, "axis": base, "robot": robot}
        for sol, res in out.plans:
            self.point_results[sol.key] = res
        self.w.undo_stack.push(
            QtCommand(SetItems(doc, values, f"Plan ({out.plans[0][0].planner or 'plan'})"))
        )
        for sol in sols:
            doc.record_study(sol)
        self.w.tree.rebuild()  # the push redrew it before the plans' inputs were recorded
        self.refresh()
        self.show_plan(0)
        if getattr(out, "note", ""):
            self.w.say(out.note)

    # --- showing --------------------------------------------------------------------------------

    def _selected(self) -> None:
        rows = {i.row() for i in self.table.selectedItems()}
        if rows:
            self.show_plan(min(rows))

    def show_plan(self, i: int) -> list[str]:
        """Colour the targets by the stations of plan ``i``; returns the station colours."""
        from core.edge_check import spacing_of

        doc = self.doc
        sols = doc.get("results")
        if not 0 <= i < len(sols):
            self.w.view.set_target_colors(None)
            self._shown = None
            self._overlays()
            self._results()
            return []
        sol = sols[i]
        pts = doc.get("targets").points
        P_by_id = {p.id: np.array(p.p, float) for p in pts}
        spacing = spacing_of(np.array(list(P_by_id.values()))) if len(P_by_id) > 1 else 0.05
        colors = station_colors(sol, P_by_id, spacing)
        res = self.point_results.get(sol.key) or {}
        adv = bool(getattr(self.w, "advanced", False))
        by_id = {
            p.id: unreached_color(getattr(res.get(p.id), "reason", "") or "", adv) for p in pts
        }  # unreached: magenta, or by reason in Advanced mode
        for pid, s in sol.assignment.items():
            if 0 <= s < len(colors):
                by_id[int(pid)] = colors[s]
        self.w.view.set_target_colors(by_id)
        self._shown = (i, colors)
        self._overlays()
        self.w.say(f"{sol.label}: {len(sol.stations)} station(s), cost {sol.cost:.3f}")
        self._results()
        return colors

    def _results(self) -> None:
        r = getattr(self.w, "results", None)
        if r is not None:
            r.refresh()  # the Results dock follows the plan shown

    def coverage(self, sol):
        """Coverage of ``sol``: along its built paths when the Paths panel holds them, else by target."""
        from doc import coverage as cv
        from doc.paths import targets_key

        doc = self.doc
        res = self.point_results.get(sol.key)
        pp = getattr(self.w, "paths", None)
        out = getattr(pp, "out", None)
        if out is not None and out.key == sol.key and getattr(pp, "_tkey", None) == targets_key(doc):
            cfg = {int(k): getattr(r, "config", "") or "" for k, r in (res or {}).items()}
            return cv.from_paths(pp.out_doc, out, cfg), "tool path"
        return cv.from_targets(doc, sol, res), "nearest target"

    def document_changed(self) -> None:
        """Another document: nothing of the shown plan stays in the view."""
        self._shown = None
        self.joint_pref.refresh()
        self._overlays()
        self.show_base_map.setChecked(False)  # its scores belong to the old cell
        self.w.view.show_floor_map()

    def follow(self, item: str) -> None:
        """Keep the shown plan's colours, coverage and ghosts in step with a changed ``item``."""
        if item == "joint_pref":
            self.joint_pref.refresh()  # undo / redo
        if self._shown is None:
            return
        if item in ("targets", "results"):
            self.show_plan(self._shown[0])  # colours and areas follow the new points / plans
        elif item in ("part", "robot", "axis", "tool", "system"):
            self._overlays()

    def base_map(self, block: bool = False, step_m: float = 0.1) -> bool:
        """Compute and draw the base placement map (worker thread unless ``block``)."""
        from doc import heatmap as hm

        doc = self.doc
        reason = why_not(doc) if doc is not None else "Open a project first."
        if reason:
            self.w.say(reason)
            return False
        n = len(doc.get("targets").points)

        def job(progress, cancelled):
            return hm.base_votes(doc, step_m, progress=progress, cancelled=cancelled)

        def draw(v):
            if not self.show_base_map.isChecked():
                self.show_base_map.blockSignals(True)
                self.show_base_map.setChecked(True)
                self.show_base_map.blockSignals(False)
            self.w.view.show_floor_map(v.xs, v.ys, hm.vote_rgba(v, n), v.best())
            self.w.say(hm.vote_text(v, n))

        self.w.busy("Scoring base positions", 0.0)
        if block:
            try:
                draw(job(lambda m, f: None, lambda: False))
            finally:
                self.w.idle()
            return True
        wk = _Worker(job)
        wk.progress.connect(lambda m, f: self.w.busy(f"Base placement: {m}", f))
        wk.finished_ok.connect(draw)
        wk.failed.connect(lambda msg: self.w.say(f"Base placement failed: {msg}"))
        wk.finished.connect(self.w.idle)
        self._map_worker = wk
        wk.start()
        return True

    def _overlays(self) -> None:
        """Redraw coverage for the shown plan (cleared when off or no plan is shown)."""
        doc, view = self.doc, self.w.view
        if hasattr(self.w, "update_legend"):
            self.w.update_legend()
        sols = doc.get("results") if doc is not None else []
        shown = self._shown if self._shown and self._shown[0] < len(sols) else None
        if shown is None or not (self.show_markers.isChecked() or self.show_ghosts.isChecked()):
            view.show_stops()
        else:
            from doc.ghosts import stop_poses

            sol = sols[shown[0]]
            poses = stop_poses(doc, sol, self.point_results.get(sol.key))
            view.show_stops(poses, shown[1], self.show_markers.isChecked(), self.show_ghosts.isChecked())
        if shown is not None and self.show_envelope.isChecked() and self.w.advanced:
            from doc.safety import reach_spheres

            view.show_envelope(reach_spheres(doc, sols[shown[0]]))
        else:
            view.show_envelope()
        if shown is None or not self.show_cov.isChecked() or doc.project.part is None:
            view.show_coverage(None)
            return
        what = self.score_by.currentData() if self.w.advanced else "stop"
        if what != "stop":
            from doc import heatmap as hm

            sol = sols[shown[0]]
            tol = getattr(self.tolerance, "result", None)
            tol = tol if tol is not None and getattr(tol, "key", "") == sol.key else None
            scores = hm.point_scores(self.point_results.get(sol.key) or {}, what, tol)
            mesh, rgb = hm.part_colors(doc, scores, what)
            view.show_coverage(mesh, rgb)
            label, unit, lo, hi = hm.SCORES[what]
            self.w.say(
                f"{label}: red {lo:g} {unit} or less, green {hi:g} {unit} or more"
                + (
                    ""
                    if scores
                    else " (nothing to show: run the tolerance check first)"
                    if what == "tolerance"
                    else ""
                )
                + "."
            )
            return
        from doc.coverage import face_colors

        cov, src = self.coverage(sols[shown[0]])
        view.show_coverage(cov.mesh, face_colors(cov, shown[1]))
        self.w.say(f"Coverage by {src}: {len(cov.stops())} stop(s) shown.")
