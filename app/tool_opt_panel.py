"""Plan ▸ Tool shape: generative end effector design (phase 14; v1 Optimize ▸ Tool geometry).
Finds the shortest tool that reaches the targets with the allowed stops, then the best bend /
offset / roll, within the ranges of Setup ▸ Tool shape. The best designs are listed; using one sets
the tool's shape and its plan in one undo step."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.undo import QtCommand
from doc.commands import SetItems
from opt.methods import METHODS

COLS = ("Design", "Reaches", "Stops", "Cost")


class ToolOptPanel(QGroupBox):
    def __init__(self, window, plan_panel):
        super().__init__("Tool design")
        self.w, self.p = window, plan_panel
        self.result = None
        self._worker = None
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.tol = QDoubleSpinBox()
        self.tol.setRange(0.5, 100)
        self.tol.setValue(5.0)
        self.tol.setSuffix(" mm")
        self.tol.setToolTip("The shortest length is found to within this.")
        f.addRow("Length accuracy", self.tol)
        lay.addLayout(f)
        adv = QWidget()
        af = QFormLayout(adv)
        af.setContentsMargins(0, 0, 0, 0)
        self.method = self._combo("tool_shape")
        af.addRow("Shape search", self.method)
        self.objective = QComboBox()
        for m in METHODS["tool_objective"]:
            if m.key != "robust":
                self.objective.addItem(m.name, m.key)
        self.objective.setToolTip("Weighted: the best design by cost. Pareto: the trade-offs, you pick.")
        af.addRow("Objective", self.objective)
        self.loop = self._combo("tool_loop")
        af.addRow("Stops", self.loop)
        self.evals = QSpinBox()
        self.evals.setRange(2, 500)
        self.evals.setValue(30)
        self.evals.setToolTip("Shape evaluations (each one plans the stops).")
        af.addRow("Shape evaluations", self.evals)
        lay.addWidget(window.advanced_only(adv))
        self.btn = QPushButton("Optimize tool shape")
        self.btn.clicked.connect(lambda: self.run())
        lay.addWidget(self.btn)
        self.curve = QLabel("")
        self.curve.setWordWrap(True)
        lay.addWidget(self.curve)
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setToolTip("Best first. Double-click a design to use it (tool shape and its plan).")
        self.table.cellDoubleClicked.connect(lambda r, _c: self.use(r))
        self.table.currentCellChanged.connect(lambda r, *_: self.preview(r))
        self.table.setVisible(False)
        lay.addWidget(self.table)
        self.use_btn = QPushButton("Use this design")
        self.use_btn.clicked.connect(lambda: self.use(self.table.currentRow()))
        self.use_btn.setVisible(False)
        lay.addWidget(self.use_btn)
        self.update_state()

    @staticmethod
    def _combo(slot: str) -> QComboBox:
        c = QComboBox()
        for m in METHODS[slot]:
            c.addItem(m.name, m.key)
            c.setItemData(c.count() - 1, m.short, 3)  # tooltip role
        return c

    def update_state(self) -> None:
        from doc.tool_opt import why_not_tool_opt

        reason = why_not_tool_opt(self.w.doc) if self._worker is None else "Optimizing..."
        self.btn.setEnabled(reason is None)
        self.btn.setToolTip(
            reason
            or "Shortest tool that reaches the targets, then the best bend / offset / roll, within the "
            "ranges of Setup ▸ Tool shape. The project changes only when you use a design."
        )

    def request(self):
        from doc.tool_opt import ToolOptRequest

        req = ToolOptRequest(L_tol_mm=self.tol.value())
        if self.w.advanced:
            req.shape_method = self.method.currentData()
            req.objective = self.objective.currentData()
            req.loop = self.loop.currentData()
            req.shape_evals = self.evals.value()
        return req

    def run(self, block: bool = False, req=None, keep=None) -> bool:
        from doc.tool_opt import optimize_tool, why_not_tool_opt

        doc = self.w.doc
        reason = why_not_tool_opt(doc)
        if reason or self._worker is not None:
            if reason:
                self.w.say(reason)
            return False
        req = req or self.request()

        def job(progress, cancelled):
            return optimize_tool(doc, req, progress, cancelled, keep=keep)

        self.w.busy("Optimizing the tool shape", 0.0)
        if block:
            try:
                r = job(lambda m, f: None, lambda: False)
            finally:
                self.w.idle()
            self._show(r)
            return True
        from app.plan_panel import _Worker

        wk = _Worker(job)
        wk.progress.connect(lambda m, f: self.w.busy(f"Tool shape: {m}", f))
        wk.finished_ok.connect(self._show)
        wk.failed.connect(lambda msg: self.w.say(f"Tool optimization failed: {msg}"))
        wk.finished.connect(self._ended)
        self._worker = wk
        self.update_state()
        wk.start()
        return True

    def _ended(self) -> None:
        self._worker = None
        self.w.idle()
        self.update_state()

    def _show(self, r) -> None:
        from doc.tool_opt import design_text

        self.result = r
        pose = self.w.doc is not None and self.w.doc.get("tool").extension.type == "pose"
        designs = list(r.designs)
        self.table.setRowCount(len(designs))
        for i, d in enumerate(designs):
            sol = d.solution
            reached, total = len(sol.assignment), len(sol.assignment) + len(sol.unreached)
            vals = (design_text(d, pose), f"{reached} / {total}", str(len(sol.stations)), f"{sol.cost:.2f}")
            for c, v in enumerate(vals):
                self.table.setItem(i, c, QTableWidgetItem(v))
        self.table.resizeColumnsToContents()
        self.table.setVisible(bool(designs))
        self.use_btn.setVisible(bool(designs))
        pts = [f"{s.L * 1000:.0f} mm: {s.reached}/{s.total}" for s in sorted(r.samples, key=lambda s: s.L)]
        self.curve.setText(("Reached by length: " + ", ".join(pts)) if pts else "")
        self.w.say(r.message or (f"{len(designs)} tool design(s) found." if designs else "No design found."))

    def preview(self, i: int) -> None:
        """Show design ``i``'s connector see-through over the tool (GitHub #8); -1: hide it."""
        designs = list(self.result.designs) if self.result is not None else []
        view = self.w.view
        view.preview_connector(
            designs[i].values if 0 <= i < len(designs) and self.w.doc is not None else None
        )

    def use(self, i: int) -> bool:
        from doc.tool_opt import use_design

        doc = self.w.doc
        designs = list(self.result.designs) if self.result is not None else []
        if doc is None or not 0 <= i < len(designs):
            return False
        d = designs[i]
        self.w.view.preview_connector(None)
        self.w.undo_stack.push(QtCommand(SetItems(doc, use_design(doc, d), "Use tool design")))
        self.p.point_results[d.solution.key] = d.point_results
        doc.record_study(d.solution)
        self.w.tree.rebuild()
        self.p.refresh()
        self.p.show_plan(0)
        return True
