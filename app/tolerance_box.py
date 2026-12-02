"""Plan ▸ Tolerance check (phase 14, Advanced mode): Monte Carlo of the shown plan under part / stop
placement tolerance (doc.tolerance)."""

from __future__ import annotations

from PySide6.QtWidgets import QDoubleSpinBox, QFormLayout, QGroupBox, QLabel, QPushButton, QSpinBox


class ToleranceBox(QGroupBox):
    def __init__(self, window, plan_panel):
        super().__init__("Tolerance check of the shown plan")
        self.w, self.p = window, plan_panel
        self._worker = None
        self.result = None
        f = QFormLayout(self)

        def spin(lo, hi, val, suffix, dec=1):
            s = QDoubleSpinBox()
            s.setRange(lo, hi)
            s.setDecimals(dec)
            s.setValue(val)
            s.setSuffix(suffix)
            return s

        self.part_mm = spin(0, 500, 2.0, " mm")
        self.part_mm.setToolTip("How far the real part may sit from where the project has it.")
        f.addRow("Part position ±", self.part_mm)
        self.part_deg = spin(0, 45, 0.5, " °", 2)
        f.addRow("Part rotation ±", self.part_deg)
        self.stop_mm = spin(0, 500, 0.0, " mm")
        self.stop_mm.setToolTip("How far the carrier may stop from each planned stop.")
        f.addRow("Stop position ±", self.stop_mm)
        self.samples = QSpinBox()
        self.samples.setRange(2, 1000)
        self.samples.setValue(50)
        f.addRow("Samples", self.samples)
        self.btn = QPushButton("Run tolerance check")
        self.btn.clicked.connect(lambda: self.run())
        f.addRow(self.btn)
        self.result_label = QLabel("")
        self.result_label.setWordWrap(True)
        f.addRow(self.result_label)

    def settings(self):
        from opt.tolerance import ToleranceSettings

        return ToleranceSettings(
            part_mm=self.part_mm.value(),
            part_deg=self.part_deg.value(),
            station_mm=self.stop_mm.value(),
            samples=self.samples.value(),
        )

    def _shown(self):
        doc = self.w.doc
        sols = doc.get("results") if doc is not None else []
        i = self.p._shown[0] if self.p._shown is not None else 0
        if not sols or not 0 <= i < len(sols):
            return None, None
        sol = sols[i]
        return sol, self.p.point_results.get(sol.key)

    def run(self, block: bool = False) -> bool:
        from doc.tolerance import summary, tolerance_of

        doc = self.w.doc
        sol, res = self._shown()
        if sol is None or res is None or self._worker is not None:
            self.w.say("Plan first (the check runs on the plan shown).")
            return False
        st = self.settings()

        def job(progress, cancelled):
            return tolerance_of(doc, sol, res, st, progress, cancelled)

        def show(r):
            self.result = r
            self.result_label.setText(summary(r))

        self.w.busy("Tolerance check", 0.0)
        if block:
            try:
                show(job(lambda m, f: None, lambda: False))
            finally:
                self.w.idle()
            return True
        from app.plan_panel import _Worker

        wk = _Worker(job)
        wk.progress.connect(lambda m, f: self.w.busy(f"Tolerance check: {m}", f))
        wk.finished_ok.connect(show)
        wk.failed.connect(lambda msg: self.w.say(f"Tolerance check failed: {msg}"))
        wk.finished.connect(self._ended)
        self._worker = wk
        self.btn.setEnabled(False)
        wk.start()
        return True

    def _ended(self) -> None:
        self._worker = None
        self.btn.setEnabled(True)
        self.w.idle()
