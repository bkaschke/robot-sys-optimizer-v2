"""The Real cell panel (design 7.7-7.9): the tool changer (tools, which tool may do each group,
change time, rack), feedback from the real controller (reach test programs, result import,
re-plan) and fiducial markers at the stations of mobile plans."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from app.undo import QtCommand
from doc.commands import SetItem, SetItems
from doc.extras import ChangerSettings, MarkerSettings
from doc.fiducials import LABELS as MARKER_LABELS
from doc.programs import FORMAT_LABELS, program_format

ANY = "(any tool)"


def _spin(lo, hi, value, suffix, step=1.0, dec=0) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setSuffix(suffix)
    s.setValue(value)
    return s


class RealCellPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self._loading = False
        lay = QVBoxLayout(self)

        g = QGroupBox("Tool changer")
        f = QFormLayout(g)
        self.tools = QListWidget()
        self.tools.setToolTip("Tools the robot can change to, besides the project's tool.")
        self.tools.setMaximumHeight(80)
        f.addRow("Extra tools", self.tools)
        self.allowed = QTableWidget(0, 2)
        self.allowed.setHorizontalHeaderLabels(["Target group", "Done by"])
        self.allowed.verticalHeader().setVisible(False)
        self.allowed.setMaximumHeight(110)
        f.addRow(self.allowed)
        self.change_s = _spin(0, 600, 15, " s")
        self.change_s.setToolTip("Time of one tool change at the rack.")
        f.addRow("Change time", self.change_s)
        row = QHBoxLayout()
        self.rack_x = _spin(-100000, 100000, 0, " mm", 100)
        self.rack_y = _spin(-100000, 100000, 0, " mm", 100)
        row.addWidget(self.rack_x)
        row.addWidget(self.rack_y)
        f.addRow("Rack x / y", row)
        b = QPushButton("Apply")
        b.setToolTip("Keep these settings; Plan (Plan panel) then plans with the changer.")
        b.clicked.connect(self._apply_changer)
        f.addRow(b)
        lay.addWidget(g)

        g = QGroupBox("Controller feedback")
        f = QFormLayout(g)
        self.fmt = QComboBox()
        for k, label in FORMAT_LABELS.items():
            self.fmt.addItem(label, k)
        f.addRow("Program", self.fmt)
        row = QHBoxLayout()
        for text, slot, tip in (
            (
                "Export reach test...",
                lambda: self.export_reach_test(),
                "One program per station + a result CSV.",
            ),
            (
                "Import results...",
                lambda: self.import_feedback(),
                "The filled result CSV (docs/FEEDBACK_CSV.md).",
            ),
            ("Re-plan", lambda: self.replan(), "Keep the stations; plan refused targets again."),
        ):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            row.addWidget(b)
        f.addRow(row)
        self.fb_info = QLabel()
        self.fb_info.setWordWrap(True)
        f.addRow(self.fb_info)
        lay.addWidget(g)

        g = QGroupBox("Station markers (mobile)")
        f = QFormLayout(g)
        self.kind = QComboBox()
        for k, label in MARKER_LABELS.items():
            self.kind.addItem(label, k)
        f.addRow("Type", self.kind)
        self.size = _spin(10, 180, 150, " mm", 10)
        f.addRow("Size", self.size)
        row = QHBoxLayout()
        self.off_x = _spin(-5000, 5000, 0, " mm", 50)
        self.off_y = _spin(-5000, 5000, -600, " mm", 50)
        row.addWidget(self.off_x)
        row.addWidget(self.off_y)
        f.addRow("Offset x / y", row)
        self.first_id = QSpinBox()
        self.first_id.setRange(0, 1000)
        f.addRow("First id", self.first_id)
        b = QPushButton("Export markers...")
        b.setToolTip("A 1:1 A4 PDF per station, the floor layout (SVG) and the marker poses (CSV).")
        b.clicked.connect(lambda: self.export_markers())
        f.addRow(b)
        lay.addWidget(g)
        lay.addStretch(1)

    @property
    def doc(self):
        return self.w.doc

    # --- state ------------------------------------------------------------------------------------

    def refresh(self) -> None:
        doc = self.doc
        if doc is None:
            return
        from core.tool import list_tools

        self._loading = True
        c = doc.get("changer")
        own = doc.get("tool").name if doc.get("tool") is not None else None
        self.tools.clear()
        for name in list_tools():
            if name == own:
                continue
            it = QListWidgetItem(name)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if name in c.tools else Qt.CheckState.Unchecked)
            self.tools.addItem(it)
        choices = [ANY, *([own] if own else []), *list_tools()]
        groups = [g.name for g in doc.get("targets").groups]
        self.allowed.setRowCount(len(groups))
        for i, name in enumerate(groups):
            self.allowed.setCellWidget(i, 0, QLabel(name))
            combo = QComboBox()
            for t in dict.fromkeys(choices):
                combo.addItem(t)
            pick = c.allowed.get(name)
            combo.setCurrentText(pick[0] if pick and len(pick) == 1 else ANY)
            self.allowed.setCellWidget(i, 1, combo)
        self.change_s.setValue(c.change_s)
        self.rack_x.setValue(c.rack_xyz[0] * 1000)
        self.rack_y.setValue(c.rack_xyz[1] * 1000)
        m = doc.get("markers")
        self.kind.setCurrentIndex(max(self.kind.findData(m.kind), 0))
        self.size.setValue(m.size_mm)
        self.off_x.setValue(m.offset_xy_mm[0])
        self.off_y.setValue(m.offset_xy_mm[1])
        self.first_id.setValue(m.first_id)
        fmt = program_format(doc)
        if fmt is not None:
            self.fmt.setCurrentIndex(self.fmt.findData(fmt))
        fb = doc.get("feedback")
        self.fb_info.setText(f"{len(fb.rows)} result rows from {fb.source}." if fb.rows else "")
        self._loading = False

    def _push(self, cmd) -> bool:
        try:
            self.doc.validate(cmd.new if isinstance(cmd, SetItems) else {cmd.item: cmd.new})
        except ValueError as e:
            self.w.say(f"Not changed: {e}")
            return False
        self.w.undo_stack.push(QtCommand(cmd))
        return True

    # --- tool changer -----------------------------------------------------------------------------

    def set_changer(
        self, tools: list[str], allowed: dict[str, str], change_s: float, rack_xy=(0.0, 0.0)
    ) -> bool:
        """Keep the changer settings (``allowed``: group -> one tool) as one undo step."""
        s = ChangerSettings(
            tools=list(tools),
            allowed={g: [t] for g, t in allowed.items() if t and t != ANY},
            rack_xyz=(float(rack_xy[0]), float(rack_xy[1]), 0.0),
            change_s=change_s,
        )
        ok = self._push(SetItem(self.doc, "changer", s, "Tool changer"))
        if ok:
            self.w.say(
                f"Tool changer: {len(s.tools)} extra tool(s); Plan uses it."
                if s.tools
                else "No tool changer."
            )
        return ok

    def _apply_changer(self) -> None:
        if self.doc is None:
            return
        tools = [
            self.tools.item(i).text()
            for i in range(self.tools.count())
            if self.tools.item(i).checkState() == Qt.CheckState.Checked
        ]
        allowed = {
            self.allowed.cellWidget(i, 0).text(): self.allowed.cellWidget(i, 1).currentText()
            for i in range(self.allowed.rowCount())
        }
        rack = (self.rack_x.value() / 1000, self.rack_y.value() / 1000)
        self.set_changer(tools, allowed, self.change_s.value(), rack)

    # --- controller feedback ----------------------------------------------------------------------

    def _plan(self):
        sol, res = self.w.paths.selected_plan()
        if sol is None:
            self.w.say("Run the planner first.")
        return sol, res

    def _folder(self, folder, sub: str, title: str) -> Path | None:
        if folder is not None:
            return Path(folder)
        doc = self.doc
        if doc.folder is not None and not self.w.is_example:
            return doc.folder / sub
        d = QFileDialog.getExistingDirectory(self, title)
        return Path(d) if d else None

    def export_reach_test(self, folder: Path | None = None) -> list[Path]:
        from doc.feedback import reach_test

        sol, res = self._plan()
        if sol is None:
            return []
        if not res:
            self.w.say("This plan has no joint solutions (loaded from a project): re-run the planner.")
            return []
        folder = self._folder(folder, "reach_test", "Folder for the reach test")
        if folder is None:
            return []
        try:
            files = reach_test(self.doc, sol, res, self.fmt.currentData(), folder)
        except ValueError as e:
            self.w.say(f"Cannot write the reach test: {e}")
            return []
        self.w.say(f"Reach test written to {folder}: run it, fill in {files[-1].name}, then Import results.")
        return files

    def import_feedback(self, path: Path | None = None) -> bool:
        from doc.feedback import disagreements, read_feedback

        sol, _res = self._plan()
        if sol is None:
            return False
        if path is None:
            f, _ = QFileDialog.getOpenFileName(self, "Controller results", "", "CSV (*.csv)")
            if not f:
                return False
            path = Path(f)
        try:
            fb, problems = read_feedback(Path(path), self.doc, sol)
        except (OSError, ValueError) as e:
            self.w.say(f"Cannot read {Path(path).name}: {e}")
            return False
        if not self._push(SetItem(self.doc, "feedback", fb, f"Import {Path(path).name}")):
            return False
        n = len(disagreements(sol, fb))
        text = f"{len(fb.rows)} result rows; {n} disagree with the plan."
        if problems:
            text += f" {len(problems)} row(s) left out: {problems[0]}" + (" …" if len(problems) > 1 else "")
        self.fb_info.setText(text)
        self.w.say(text + (" Re-plan to use them." if n else ""))
        return True

    def replan(self) -> bool:
        from doc.feedback import replan_with_feedback

        sol, res = self._plan()
        fb = self.doc.get("feedback") if self.doc is not None else None
        if sol is None or fb is None or not fb.rows:
            self.w.say("Import the controller's results first.")
            return False
        new, res2 = replan_with_feedback(self.doc, sol, res, fb, self.w.plan.request())
        self.w.plan.point_results[new.key] = res2
        sols = [new, *[s for s in self.doc.get("results") if s.key != new.key]]
        if not self._push(SetItems(self.doc, {"results": sols}, "Re-plan with controller feedback")):
            return False
        self.doc.record_study(new)
        self.w.tree.rebuild()
        self.w.plan.refresh()
        self.w.plan.show_plan(0)
        self.w.say(f"{new.label} (controller refused {int(new.breakdown.get('controller refusals', 0))}).")
        return True

    # --- markers ----------------------------------------------------------------------------------

    def marker_settings(self) -> MarkerSettings:
        return MarkerSettings(
            kind=self.kind.currentData(),
            size_mm=self.size.value(),
            offset_xy_mm=(self.off_x.value(), self.off_y.value()),
            first_id=self.first_id.value(),
        )

    def export_markers(self, folder: Path | None = None) -> list[Path]:
        from doc.fiducials import export_markers

        sol, _res = self._plan()
        if sol is None:
            return []
        s = self.marker_settings()
        if s != self.doc.get("markers") and not self._push(
            SetItem(self.doc, "markers", s, "Marker settings")
        ):
            return []
        folder = self._folder(folder, "markers", "Folder for the markers")
        if folder is None:
            return []
        try:
            files = export_markers(self.doc, sol, s, folder)
        except (ValueError, RuntimeError) as e:
            self.w.say(f"Cannot make the markers: {e}")
            return []
        self.w.say(f"{len(files) - 2} marker page(s), layout and poses written to {folder}. Print at 100 %.")
        return files
