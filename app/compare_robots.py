"""Compare robots on the open project (phase 13; user, 2026-12-02): pick robots, plan the cell with
each (doc.compare), see stops / points reached / cost side by side and put the chosen robot, with
its plans, into the project as one undo step."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.undo import QtCommand
from doc.commands import SetItems
from doc.plan import LABELS, PRESETS

COLS = ("Robot", "Stops", "Reached", "Cost", "Note")


class CompareRobots(QGroupBox):
    def __init__(self, window):
        super().__init__("Compare robots on this project")
        self.w = window
        self.rows: list = []
        self._worker = None
        lay = QVBoxLayout(self)
        self.robots = QListWidget()
        self.robots.setMaximumHeight(110)
        self.robots.setToolTip("Tick the robots to try on the open project (same base, tool and targets).")
        from core.robot import list_robots

        for name in list_robots():
            it = QListWidgetItem(name)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Unchecked)
            self.robots.addItem(it)
        lay.addWidget(self.robots)
        row = QHBoxLayout()
        self.preset = QComboBox()
        for p in PRESETS:
            if p != "check":
                self.preset.addItem(LABELS.get(p, p), p)
        self.preset.setCurrentIndex(max(self.preset.findData("quick"), 0))
        row.addWidget(self.preset, 1)
        self.run_btn = QPushButton("Compare")
        self.run_btn.clicked.connect(lambda: self.run())
        row.addWidget(self.run_btn)
        lay.addLayout(row)
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setToolTip("Best first. Double-click a robot to use it (with its plans).")
        self.table.cellDoubleClicked.connect(lambda r, _c: self.use_row(r))
        lay.addWidget(self.table)
        b = QPushButton("Use this robot")
        b.clicked.connect(lambda: self.use_row(self.table.currentRow()))
        lay.addWidget(b)

    def check(self, names) -> None:
        names = set(names)
        for i in range(self.robots.count()):
            it = self.robots.item(i)
            it.setCheckState(Qt.CheckState.Checked if it.text() in names else Qt.CheckState.Unchecked)

    def checked(self) -> list[str]:
        return [
            self.robots.item(i).text()
            for i in range(self.robots.count())
            if self.robots.item(i).checkState() == Qt.CheckState.Checked
        ]

    def run(self, block: bool = False) -> bool:
        from doc.plan import why_not

        doc = self.w.doc
        names = self.checked()
        if doc is None or not names:
            self.w.say("Tick at least one robot to compare.")
            return False
        reason = why_not(doc)
        if reason:
            self.w.say(reason)
            return False
        if self._worker is not None:
            return False
        from doc.compare import compare_robots

        preset = self.preset.currentData()

        def job(progress, cancelled):
            return compare_robots(doc, names, preset, progress, cancelled)

        self.run_btn.setEnabled(False)
        self.w.busy(f"Comparing {len(names)} robot(s)", 0.0)
        if block:
            try:
                rows = job(lambda m, f: None, lambda: False)
            finally:
                self.run_btn.setEnabled(True)
                self.w.idle()
            self._show(rows)
            return True
        from app.plan_panel import _Worker

        wk = _Worker(job)
        wk.progress.connect(lambda m, f: self.w.busy(f"Comparing robots: {m}", f))
        wk.finished_ok.connect(self._show)
        wk.failed.connect(lambda msg: self.w.say(f"Compare failed: {msg}"))
        wk.finished.connect(self._ended)
        self._worker = wk
        wk.start()
        return True

    def _ended(self) -> None:
        self._worker = None
        self.run_btn.setEnabled(True)
        self.w.idle()

    def _show(self, rows) -> None:
        self.rows = list(rows)
        self.table.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            vals = (
                r.robot,
                "" if r.error else str(r.stations),
                "" if r.error else f"{r.reached} / {r.total}",
                "" if r.error else f"{r.cost:.2f}",
                r.error,
            )
            for c, v in enumerate(vals):
                self.table.setItem(i, c, QTableWidgetItem(v))
        self.table.resizeColumnsToContents()
        if self.rows:
            self.w.say(f"Compared {len(self.rows)} robot(s); best: {self.rows[0].robot}.")

    def use_row(self, i: int) -> bool:
        """Put row ``i``'s robot and its plans into the project (one undo step)."""
        doc = self.w.doc
        if doc is None or not 0 <= i < len(self.rows):
            return False
        r = self.rows[i]
        if r.error or r.item is None:
            self.w.say(f"{r.robot} has no plan: {r.error}")
            return False
        sols = [sol for sol, _res in r.plans]
        self.w.undo_stack.push(
            QtCommand(SetItems(doc, {"robot": r.item, "results": sols}, f"Use robot {r.robot}"))
        )
        plan = self.w.plan
        for sol, res in r.plans:
            plan.point_results[sol.key] = res
            doc.record_study(sol)
        self.w.tree.rebuild()
        plan.refresh()
        plan.show_plan(0)
        return True
