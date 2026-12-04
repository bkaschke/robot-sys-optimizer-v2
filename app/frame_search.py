"""Find the rail / gantry position (phase 13) in the Plan panel: score frames around the part, plan
the best few (doc.frame) and use the chosen one, with its plans, as one undo step."""

from __future__ import annotations

from PySide6.QtWidgets import QGroupBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout

from app.undo import QtCommand
from doc.commands import SetItems

COLS = ("Frame", "Stops", "Reached", "Cost", "Note")


class FrameSearch(QGroupBox):
    def __init__(self, window, plan_panel):
        super().__init__("Rail / gantry position")
        self.w, self.p = window, plan_panel
        self.rows: list = []
        self._worker = None
        lay = QVBoxLayout(self)
        self.btn = QPushButton("Find rail / gantry position")
        self.btn.clicked.connect(lambda: self.run())
        lay.addWidget(self.btn)
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setToolTip(
            "Best first. Double-click a frame to use it (the axis moves, its plans come along)."
        )
        self.table.cellDoubleClicked.connect(lambda r, _c: self.use(r))
        self.table.setVisible(False)
        lay.addWidget(self.table)
        self.use_btn = QPushButton("Use this position")
        self.use_btn.clicked.connect(lambda: self.use(self.table.currentRow()))
        self.use_btn.setVisible(False)
        lay.addWidget(self.use_btn)
        self.update_state()

    def update_state(self) -> None:
        from doc.frame import why_not_frames

        reason = why_not_frames(self.w.doc) if self._worker is None else "Searching..."
        self.btn.setEnabled(reason is None)
        self.btn.setToolTip(
            reason
            or "Try rail / gantry frames around the part (standoff, along / across, mount height), "
            "plan the best few and list them. The project changes only when you use one."
        )

    def run(self, block: bool = False, settings=None) -> bool:
        from doc.frame import find_frames, why_not_frames

        doc = self.w.doc
        reason = why_not_frames(doc)
        if reason or self._worker is not None:
            if reason:
                self.w.say(reason)
            return False
        preset = self.p.preset.currentData()
        preset = "quick" if preset in (None, "check") else preset

        def job(progress, cancelled):
            return find_frames(doc, settings, preset, progress, cancelled)

        self.w.busy("Finding the rail / gantry position", 0.0)
        if block:
            try:
                rows = job(lambda m, f: None, lambda: False)
            finally:
                self.w.idle()
            self._show(rows)
            return True
        from app.plan_panel import _Worker

        wk = _Worker(job)
        wk.progress.connect(lambda m, f: self.w.busy(f"Finding position: {m}", f))
        wk.finished_ok.connect(self._show)
        wk.failed.connect(lambda msg: self.w.say(f"Position search failed: {msg}"))
        wk.finished.connect(self._ended)
        self._worker = wk
        self.update_state()
        wk.start()
        return True

    def _ended(self) -> None:
        self._worker = None
        self.w.idle()
        self.update_state()

    def _show(self, rows) -> None:
        self.rows = list(rows)
        self.table.setRowCount(len(self.rows))
        for i, r in enumerate(self.rows):
            ok = not r.error
            vals = (
                r.text,
                str(r.stations) if ok else "",
                f"{r.reached} / {r.total}" if ok else "",
                f"{r.cost:.2f}" if ok else "",
                r.error,
            )
            for c, v in enumerate(vals):
                self.table.setItem(i, c, QTableWidgetItem(v))
        self.table.resizeColumnsToContents()
        self.table.setVisible(bool(self.rows))
        self.use_btn.setVisible(bool(self.rows))
        msg = f"{len(self.rows)} position(s) found." if self.rows else "No usable position found."
        best = self.rows[0] if self.rows and not self.rows[0].error else None
        if best is not None and best.short:
            from doc.axis_length import LABEL

            what = LABEL.get(self.w.doc.get("system").kind, "axis")
            msg += (
                f" The best one leaves {best.short} point(s) out of reach because the {what} is too "
                "short: turn on Adaptive length (Plan panel) to lengthen it to the part."
            )
        elif best is not None and best.lengthened:
            from doc.axis_length import describe

            msg += f" Adaptive length: the axis is lengthened to {describe(best.base)}."
        self.w.say(msg)

    def use(self, i: int) -> bool:
        from doc.frame import use_frame

        doc = self.w.doc
        if doc is None or not 0 <= i < len(self.rows):
            return False
        r = self.rows[i]
        if r.error or not r.plans:
            self.w.say(f"That position has no plan: {r.error}")
            return False
        self.w.undo_stack.push(QtCommand(SetItems(doc, use_frame(doc, r), f"Use position {r.text}")))
        for sol, res in r.plans:
            self.p.point_results[sol.key] = res
            doc.record_study(sol)
        self.w.tree.rebuild()
        self.p.refresh()
        self.p.show_plan(0)
        return True
