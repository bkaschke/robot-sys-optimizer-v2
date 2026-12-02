"""The Studies panel (design 7.5): set up a multi-run study (parts x end effectors x axis
types), run it in worker processes with progress and Cancel, and read the results in a sortable
table; double-click a row to open that run's project, export the table as CSV. The runs are
``doc.study``; an earlier study folder opens with *Open study...* (and resumes with Run)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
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
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from doc import study as st
from doc.plan import LABELS, PRESETS

ROOT = Path(__file__).resolve().parents[1]
MANDRELS = ROOT / "assets" / "parts" / "mandrels"
PART_TYPES = "Parts (*.step *.stp *.stl *.obj *.ply)"
HEADERS = (
    "Run",
    "Part",
    "Tool",
    "Axis",
    "Stations",
    "Reached",
    "Of",
    "Cycle (s)",
    "Cost",
    "Time (s)",
    "Notes",
)
FIELDS = (
    "index",
    "part",
    "tool",
    "axis",
    "stations",
    "reached",
    "total",
    "cycle_s",
    "cost",
    "seconds",
    "note",
)


class _Num(QTableWidgetItem):
    """A cell that sorts by number (empty cells last)."""

    def __lt__(self, other) -> bool:
        a, b = self.data(Qt.ItemDataRole.UserRole + 1), other.data(Qt.ItemDataRole.UserRole + 1)
        if a is None or b is None:
            return b is None and a is not None
        return a < b


class _Runner(QThread):
    progress = Signal(int, int, object)
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, spec, folder, workers):
        super().__init__()
        self.spec, self.folder, self.workers, self.cancel = spec, folder, workers, False

    def run(self) -> None:
        try:
            rows = st.run_study(
                self.spec,
                self.folder,
                self.workers,
                lambda d, n, row: self.progress.emit(d, n, row),
                lambda: self.cancel,
            )
        except Exception as e:  # noqa: BLE001 - shown to the user, the app keeps running
            self.failed.emit(f"{type(e).__name__}: {e}")
            return
        self.finished_ok.emit(rows)


class StudyPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.folder: Path | None = None
        self._runner = None
        lay = QVBoxLayout(self)
        from app.compare_robots import CompareRobots

        self.compare = CompareRobots(window)
        lay.addWidget(self.compare)

        g = QGroupBox("Parts")
        v = QVBoxLayout(g)
        self.parts = QListWidget()
        self.parts.setMaximumHeight(90)
        v.addWidget(self.parts)
        row = QHBoxLayout()
        for label, fn in (
            ("Add parts...", lambda: self.add_parts()),
            ("Add mandrels", self.add_mandrels),
            ("Remove", self._remove_part),
        ):
            b = QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        lay.addWidget(g)

        g = QGroupBox("End effectors and axis types")
        h = QHBoxLayout(g)
        self.tools = QListWidget()
        self.axes = QListWidget()
        from core.tool import list_tools

        for lst, items in (
            (self.tools, [(n, n) for n in list_tools()]),
            (self.axes, [(st.AXIS_LABELS[a], a) for a in st.AXES]),
        ):
            lst.setMaximumHeight(100)
            for text, data in items:
                it = QListWidgetItem(text)
                it.setData(Qt.ItemDataRole.UserRole, data)
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(Qt.CheckState.Unchecked)
                lst.addItem(it)
            lst.itemChanged.connect(lambda _i: self._count())
            h.addWidget(lst)
        lay.addWidget(g)

        f = QFormLayout()
        self.robot = QComboBox()
        from core.robot import list_robots

        self.robot.addItems(list_robots())
        self.robot.setCurrentText("ur20")
        f.addRow("Robot", self.robot)
        self.preset = QComboBox()
        for p in PRESETS:
            self.preset.addItem(LABELS[p], p)
        self.preset.setCurrentIndex(self.preset.findData("quick"))
        self.preset.currentIndexChanged.connect(lambda _i: self._count())
        f.addRow("Planner", self.preset)
        self.spacing = QDoubleSpinBox()
        self.spacing.setRange(20, 5000)
        self.spacing.setValue(400)
        self.spacing.setSuffix(" mm")
        self.spacing.setToolTip("Target grid on each part's upward faces.")
        f.addRow("Target spacing", self.spacing)
        self.workers = QSpinBox()
        self.workers.setRange(1, 64)
        self.workers.setValue(st.default_workers(64))
        self.workers.setToolTip("Runs at once (one process each); set from the cores and free memory.")
        self.workers.valueChanged.connect(lambda _v: self._count())
        f.addRow("Runs at once", self.workers)
        lay.addLayout(f)
        self.count = QLabel()
        lay.addWidget(self.count)

        row = QHBoxLayout()
        self.run_btn = QPushButton("Run study...")
        self.run_btn.setToolTip("Pick a folder for the study; a folder with an earlier study resumes it.")
        self.run_btn.clicked.connect(lambda: self.run())
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel)
        b = QPushButton("Open study...")
        b.clicked.connect(lambda: self.open_study())
        for x in (self.run_btn, self.cancel_btn, b):
            row.addWidget(x)
        lay.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setVisible(False)
        lay.addWidget(self.bar)
        self.status = QLabel()
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSortingEnabled(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setToolTip("Click a header to sort; double-click a run to open it.")
        self.table.cellDoubleClicked.connect(lambda r, _c: self.open_run(r))
        lay.addWidget(self.table, 1)
        b = QPushButton("Export CSV...")
        b.clicked.connect(lambda: self.export_csv())
        lay.addWidget(b)
        self.rows: list[dict] = []
        self._count()

    # --- set up --------------------------------------------------------------------------------

    def add_parts(self, paths=None) -> None:
        if paths is None:
            files, _ = QFileDialog.getOpenFileNames(self, "Parts for the study", "", PART_TYPES)
            paths = files
        have = {self.parts.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.parts.count())}
        for p in paths:
            p = str(Path(p).resolve())
            if p in have:
                continue
            it = QListWidgetItem(Path(p).name)
            it.setData(Qt.ItemDataRole.UserRole, p)
            it.setToolTip(p)
            self.parts.addItem(it)
            have.add(p)
        self._count()

    def add_mandrels(self) -> None:
        self.add_parts(sorted(MANDRELS.glob("*.stl")))

    def _remove_part(self) -> None:
        r = self.parts.currentRow()
        if r >= 0:
            self.parts.takeItem(r)
            self._count()

    @staticmethod
    def _checked(lst: QListWidget) -> list[str]:
        return [
            lst.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(lst.count())
            if lst.item(i).checkState() == Qt.CheckState.Checked
        ]

    def set_choice(self, tools=None, axes=None) -> None:
        for lst, want in ((self.tools, tools), (self.axes, axes)):
            if want is None:
                continue
            for i in range(lst.count()):
                it = lst.item(i)
                on = it.data(Qt.ItemDataRole.UserRole) in want
                it.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self._count()

    def spec(self) -> st.StudySpec:
        return st.StudySpec(
            robot=self.robot.currentText(),
            parts=[self.parts.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.parts.count())],
            tools=self._checked(self.tools),
            axes=self._checked(self.axes),
            preset=self.preset.currentData(),
            spacing_mm=self.spacing.value(),
        )

    def _count(self) -> None:
        s = self.spec()
        n = len(s.parts) * len(s.tools) * len(s.axes)
        if not n:
            self.count.setText("Pick parts, end effectors and axis types.")
            return
        mins = st.estimate_s(s, self.workers.value()) / 60
        self.count.setText(f"{n} runs, about {mins:.0f} min with {self.workers.value()} at once.")

    # --- run -----------------------------------------------------------------------------------

    def run(self, folder: Path | None = None, block: bool = False) -> bool:
        if self._runner is not None:
            return False
        spec = self.spec()
        problems = spec.check()
        if problems:
            self.w.say("Study not started: " + "; ".join(problems) + ".")
            return False
        if folder is None:
            d = QFileDialog.getExistingDirectory(self, "Folder for the study (an earlier study resumes)")
            if not d:
                return False
            folder = Path(d)
        self.folder = Path(folder)
        self.rows = []
        self.table.setRowCount(0)
        self._runner = _Runner(spec, self.folder, self.workers.value())
        self._runner.progress.connect(self._progress)
        self._runner.finished_ok.connect(self._finished)
        self._runner.failed.connect(self._failed)
        self.run_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.bar.setVisible(True)
        self.bar.setRange(0, len(st.runs(spec)))
        self.bar.setValue(0)
        self.status.setText("Starting the runs...")
        self.w.busy("Study: starting the runs...", 0.0, paint=True)
        self._runner.start()
        if block:
            from PySide6.QtWidgets import QApplication

            while self._runner is not None:
                self._runner.wait(50)
                QApplication.processEvents()
        return True

    def cancel(self) -> None:
        if self._runner is not None:
            self._runner.cancel = True
            self.status.setText("Cancelling: runs already planning finish first.")

    def _progress(self, done: int, n: int, row: dict) -> None:
        self.bar.setValue(done)
        self.w.busy(f"Study: {done} of {n} runs", done / max(n, 1))
        what = row["error"] or f"{row['reached']}/{row['total']} reached"
        self.status.setText(f"{done} of {n}: {Path(row['part']).name}, {row['tool']}, {row['axis']}: {what}")

    def _done(self) -> None:
        if self._runner is not None:
            self._runner.wait()
        self._runner = None
        self.run_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.bar.setVisible(False)
        self.w.idle()

    def _finished(self, rows: list[dict]) -> None:
        self._done()
        self.show_rows(rows)
        bad = sum(1 for r in rows if r["error"])
        n = len(st.runs(self.spec()))
        msg = f"{len(rows)} of {n} runs done" + (f", {bad} failed (see Notes)" if bad else "") + "."
        self.status.setText(msg)
        self.w.say(f"Study: {msg}")

    def _failed(self, msg: str) -> None:
        self._done()
        self.status.setText(msg)
        self.w.say(f"Study stopped: {msg}")

    # --- results -------------------------------------------------------------------------------

    def column(self, field: str) -> int:
        return FIELDS.index(field)

    def show_rows(self, rows: list[dict]) -> None:
        self.rows = list(rows)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = {
                **r,
                "index": r["index"] + 1,
                "part": Path(r["part"]).name,
                "axis": st.AXIS_LABELS.get(r["axis"], r["axis"]),
                "note": r["error"] or r.get("warnings", ""),
            }
            for c, f in enumerate(FIELDS):
                v = vals.get(f)
                num = isinstance(v, (int, float)) and not isinstance(v, bool)
                it = _Num("" if v is None else f"{v:g}" if num else str(v))
                it.setData(Qt.ItemDataRole.UserRole + 1, v if num else (None if v in (None, "") else str(v)))
                if c == 0:
                    it.setData(Qt.ItemDataRole.UserRole, r["key"])
                if r["error"]:
                    it.setForeground(Qt.GlobalColor.darkRed)
                self.table.setItem(i, c, it)
        self.table.setSortingEnabled(True)
        self.table.resizeColumnsToContents()

    def row_key(self, row: int) -> str:
        return self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)

    def open_run(self, row: int) -> bool:
        """Open the run shown in table row ``row`` (whatever the sort) as the project."""
        if self.folder is None or not 0 <= row < self.table.rowCount():
            return False
        key = self.row_key(row)
        r = next((x for x in self.rows if x["key"] == key), None)
        if r is not None and r["error"]:
            self.w.say(f"Run {r['index'] + 1} failed: {r['error']}")
            return False
        folder = self.folder / "runs" / key
        if not (folder / st.RUN_FILE).is_file():
            self.w.say("That run has no project (not finished).")
            return False
        return self.w.open_folder(folder)

    def open_study(self, folder: Path | None = None) -> bool:
        if folder is None:
            d = QFileDialog.getExistingDirectory(self, "Open a study folder")
            if not d:
                return False
            folder = Path(d)
        spec, rows = st.load_rows(Path(folder))
        if spec is None:
            self.w.say(f"{folder} holds no study ({st.STUDY_FILE}).")
            return False
        self.folder = Path(folder)
        self.parts.clear()
        self.add_parts(spec.parts)
        self.set_choice(tools=spec.tools, axes=spec.axes)
        self.robot.setCurrentText(spec.robot)
        self.preset.setCurrentIndex(max(0, self.preset.findData(spec.preset)))
        self.spacing.setValue(spec.spacing_mm)
        self.show_rows(rows)
        n = len(st.runs(spec))
        self.status.setText(
            f"{len(rows)} of {n} runs finished" + (" (Run resumes the rest)." if len(rows) < n else ".")
        )
        return True

    def export_csv(self, path: Path | None = None) -> Path | None:
        if not self.rows:
            self.w.say("Run a study first.")
            return None
        if path is None:
            f, _ = QFileDialog.getSaveFileName(self, "Export the study table", "study.csv", "CSV (*.csv)")
            if not f:
                return None
            path = Path(f)
        path = Path(path)
        path.write_text(st.table_csv(self.rows), encoding="utf-8")
        self.w.say(f"Study table written: {path}")
        return path
