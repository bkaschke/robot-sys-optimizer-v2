"""The Quote panel (design 7.2): five guided steps from a part to a PDF report. Each row shows a
tick or, in words, what is missing, next to the control that does the step. It drives the other
panels (pick tools, targets, setup, plan); nothing here keeps its own copy of the project.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.undo import QtCommand
from doc.commands import SetItem
from doc.quote import LABELS, PROCESSES, SPACING_MM, StepState, apply_process, steps
from doc.report import export_report
from doc.system import LABELS as SYSTEM_LABELS
from doc.system import SYSTEMS

PROCESS_LABELS = {
    "sanding": "Sanding / polishing",
    "scanning": "Scanning / inspection",
    "grinding": "Grinding",
}


class QuotePanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.reported = False
        self.rows: dict[str, tuple[QLabel, QLabel]] = {}
        lay = QVBoxLayout(self)
        from PySide6.QtWidgets import QPushButton as _Btn

        self.engineering_btn = _Btn("Open in engineering mode")  # shown in Quick quote mode
        self.engineering_btn.setToolTip("Every panel and setting, with this project as it is.")
        self.engineering_btn.clicked.connect(lambda: self.w.set_mode("engineering"))
        self.engineering_btn.setVisible(False)
        lay.addWidget(self.engineering_btn)
        intro = QLabel("Work down the steps. Each one says what it still needs.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        grid = QGridLayout()
        lay.addLayout(grid)
        actions = {
            "part": self._part_controls(),
            "surfaces": self._surface_controls(),
            "equipment": self._equipment_controls(),
            "run": self._button("Run quick plan", lambda: self.run(), "Find where the robot should stand."),
            "paths": self._button(
                "Build paths",
                lambda: self.build_paths(),
                "Optional: the robot paths with default settings, for a simulated cycle time.",
            ),
            "report": self._button(
                "Export PDF...", lambda: self.export(), "Write the report (HTML and PDF)."
            ),
        }
        self.actions = actions
        for r, step in enumerate(LABELS):
            title = QLabel()
            note = QLabel()
            note.setWordWrap(True)
            grid.addWidget(title, 2 * r, 0)
            grid.addWidget(actions[step], 2 * r, 1)
            grid.addWidget(note, 2 * r + 1, 0, 1, 2)
            self.rows[step] = (title, note)
        self.metrics = QLabel()
        self.metrics.setWordWrap(True)
        self.metrics.setTextFormat(Qt.TextFormat.RichText)
        self.metrics.setVisible(False)
        lay.addWidget(self.metrics)
        lay.addStretch(1)

    # --- controls ---------------------------------------------------------------------------------

    @staticmethod
    def _button(text, slot, tip="") -> QPushButton:
        b = QPushButton(text)
        b.setToolTip(tip)
        b.clicked.connect(slot)
        return b

    def _part_controls(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(
            self._button("Open part...", self.w.import_dialog, "A STEP file, or an STL / OBJ / PLY mesh.")
        )
        h.addWidget(self._button("Example...", self.w.open_dialog, "Open a project folder or an example."))
        return w

    def _surface_controls(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(
            self._button(
                "Pick faces", lambda: self.w.set_tool_mode("Face"), "Click faces of the part in the view."
            )
        )
        self.process = QComboBox()
        for p in PROCESSES:
            self.process.addItem(PROCESS_LABELS[p], p)
        self.process.setToolTip("Sets the point spacing and how much the tool may tilt or stand off.")
        h.addWidget(self.process)
        h.addWidget(self._button("Make targets", lambda: self.make_targets(self.process.currentData())))
        return w

    def _equipment_controls(self) -> QWidget:
        from core.robot import list_robots
        from core.tool import list_tools

        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        self.robot = QComboBox()
        self.robot.addItem("Robot...", None)
        for n in list_robots():
            self.robot.addItem(n, n)
        self.robot.activated.connect(
            lambda _i: self.robot.currentData() and self.w.setup.set_robot(self.robot.currentData())
        )
        self.tool = QComboBox()
        self.tool.addItem("Tool...", None)
        for n in list_tools():
            self.tool.addItem(n, n)
        self.tool.activated.connect(
            lambda _i: self.tool.currentData() and self.w.setup.set_tool(self.tool.currentData())
        )
        self.system = QComboBox()
        for s in SYSTEMS:
            self.system.addItem(SYSTEM_LABELS[s], s)
        self.system.setToolTip(
            "How the robot is carried: standing still, on a rail, a gantry, a mobile base..."
        )
        self.system.activated.connect(lambda _i: self.w.setup.set_system(self.system.currentData()))
        for c in (self.robot, self.tool, self.system):
            h.addWidget(c)
        return w

    # --- state ------------------------------------------------------------------------------------

    def states(self) -> dict[str, StepState]:
        doc = self.w.doc
        if doc is None:
            return {s: StepState(s, False, "Open a part or an example.") for s in LABELS}
        return {s.step: s for s in steps(doc, self.reported, self._paths_out() is not None)}

    def _paths_out(self):
        """The built paths of the quoted plan (the best, first one), or None."""
        doc = self.w.doc
        sols = doc.get("results") if doc is not None else []
        pp = getattr(self.w, "paths", None)
        out = getattr(pp, "out", None)
        return out if sols and out is not None and out.key == sols[0].key else None

    def _metrics(self) -> None:
        """The quote's numbers once there is a plan (review round 2026-12-02)."""
        doc = self.w.doc
        sols = doc.get("results") if doc is not None else []
        if not sols:
            self.metrics.setVisible(False)
            return
        from doc.results import summary

        sol = sols[0]
        out = self._paths_out()
        if out is not None:
            cyc, src = out.cycle, "simulated"
        else:
            cyc, src = ({"total": sol.cycle_s} if sol.cycle_s else None), "estimated"
        s = summary(doc, sol, self.w.plan.point_results.get(sol.key), cyc, src)
        robot, tool = doc.get("robot"), doc.get("tool")
        rows = [
            ("Stops", f"{s.stops}"),
            ("Points reached", f"{s.reached} / {s.points} ({s.reach_pct:.1f} %)"),
            (
                f"Cycle time ({src})" if s.cycle else "Cycle time",
                f"{s.cycle['total'] / 60:.1f} min" if s.cycle else "build the paths to simulate it",
            ),
            ("Arm configuration changes", f"{s.config_changes}"),
            ("Robot", robot.name if robot is not None else "-"),
            ("Tool", tool.name if tool is not None else "-"),
            ("Carried on", SYSTEM_LABELS.get(doc.get("system").kind, doc.get("system").kind)),
        ]
        self.metrics.setText(
            f"<b>Quote: {sol.label}</b><table cellspacing=3>"
            + "".join(f"<tr><td>{a}</td><td><b>{b}</b></td></tr>" for a, b in rows)
            + "</table>"
        )
        self.metrics.setVisible(True)

    def refresh(self) -> None:
        doc = self.w.doc
        if doc is not None:
            for combo, value in ((self.robot, doc.get("robot")), (self.tool, doc.get("tool"))):
                i = combo.findData(value.name if value is not None else None)
                combo.setCurrentIndex(max(i, 0))
            self.system.setCurrentIndex(max(self.system.findData(doc.get("system").kind), 0))
        for step, st in self.states().items():
            title, note = self.rows[step]
            title.setText(f"{'✓' if st.done else '○'}  {LABELS[step]}")
            note.setText(st.missing)
            note.setVisible(bool(st.missing))
        self._metrics()
        walk = getattr(self.w, "walk", None)
        if walk is not None:
            walk.update()

    def step_widget(self, step: str):
        """The control of a step (highlighted by the walkthrough)."""
        return self.actions[step]

    def document_changed(self) -> None:
        self.reported = False
        self.refresh()

    def _blocked(self, upto: str) -> bool:
        """Says the first earlier step that is not done (and returns True), else False."""
        states = self.states()
        for step in LABELS:
            if step == upto:
                return False
            if not states[step].done and not states[step].optional:
                self.w.say(f"Step {LABELS[step]} first: {states[step].missing}")
                return True
        return False

    # --- steps ------------------------------------------------------------------------------------

    def make_targets(self, process: str) -> bool:
        """Points on the selected faces at the process spacing, with the process tolerances
        (one undo step)."""
        if self._blocked("surfaces"):
            return False
        if not self.w.tools.selected:
            self.w.say("Click the faces of the part to work on first (Pick faces).")
            return False
        t = self.w.targets
        t.method.setCurrentIndex(t.method.findData("grid"))
        for key in ("row_mm", "col_mm"):
            t.fields[key].blockSignals(True)
            t.fields[key].setValue(SPACING_MM[process])
            t.fields[key].blockSignals(False)
        stack = self.w.undo_stack
        stack.beginMacro(f"Make {process} targets")
        try:
            if not t.generate():
                return False
            name = t.current_group()
            targets = apply_process(self.w.doc.get("targets"), name, process)
            stack.push(QtCommand(SetItem(self.w.doc, "targets", targets, f"{process} tolerances")))
        finally:
            stack.endMacro()
        self.refresh()
        return True

    def run(self, block: bool = False) -> bool:
        if self._blocked("run"):
            return False
        p = self.w.plan
        p.preset.setCurrentIndex(p.preset.findData("quick"))
        return p.run(block=block)

    def build_paths(self, block: bool = False) -> bool:
        """Step 5: the best plan's paths with default settings (PathSettings())."""
        if self._blocked("paths"):
            return False
        from doc.paths import PathSettings

        sols = self.w.doc.get("results")
        self.w.plan.select_key(sols[0].key)
        return self.w.paths.build(block=block, settings=PathSettings())

    def _screenshot(self) -> bytes | None:
        try:
            with tempfile.TemporaryDirectory() as d:
                f = Path(d) / "view.png"
                self.w.view.plotter.screenshot(str(f))
                return f.read_bytes()
        except Exception:  # noqa: BLE001 - the report works without the picture
            return None

    def default_folder(self) -> Path | None:
        doc = self.w.doc
        if doc.folder is not None and not self.w.is_example:
            return doc.folder / "reports"
        return None

    def export(self, out_dir: Path | None = None) -> Path | None:
        """Write the report of the best plan; returns the PDF (or the HTML without Edge)."""
        if self._blocked("report"):
            return None
        out_dir = out_dir or self.default_folder()
        if out_dir is None:
            d = QFileDialog.getExistingDirectory(self, "Folder for the report")
            if not d:
                return None
            out_dir = Path(d)
        doc = self.w.doc
        sol = doc.get("results")[0]
        shot = self._screenshot()
        self.w.busy("Writing the report (HTML and PDF)...", paint=True)
        try:
            out = self._paths_out()
            html, pdf, msg = export_report(
                doc,
                sol,
                self.w.plan.point_results.get(sol.key),
                out_dir,
                shot,
                cycle=out.cycle if out is not None else None,
            )
        finally:
            self.w.idle()
        self.reported = True
        self.refresh()
        self.w.say(msg)
        return pdf or html
