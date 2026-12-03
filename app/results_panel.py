"""Results dock (review round 2026-12-02): the plan selected in the Plan list as a reach study:
summary, per stop, per point (select a row = the robot at that pose, the point highlighted; the
arrow keys step through the points), joint angles and speeds over the built paths, CSV export."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from doc import results as rs

POINT_HEAD = ("Point", "Group", "Stop", "Status", "Why", "Config", "Clearance mm", "Limit margin °", "Manip.")
STOP_HEAD = ("Stop", "Points", "Arm configurations", "Axis", "Time s")
CYCLE_PARTS = (
    ("process", "process"),
    ("approach", "approach"),
    ("joint", "joint moves"),
    ("carrier", "axis travel"),
    ("settle", "settle"),
)


class _Num(QTableWidgetItem):
    """Sorts by number where both cells are numbers ("" last)."""

    def __lt__(self, other):
        a, b = self.data(Qt.ItemDataRole.UserRole), other.data(Qt.ItemDataRole.UserRole)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a < b
        if isinstance(a, (int, float)) != isinstance(b, (int, float)):
            return isinstance(a, (int, float))
        return str(a) < str(b)


class ResultsPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.sol = self.res = self.out = None
        self._poses = None
        self._rows: list[dict] = []
        self.joint_lines = 0
        lay = QVBoxLayout(self)
        self.title = QLabel("")
        self.title.setWordWrap(True)
        lay.addWidget(self.title)
        self.tabs = QTabWidget()
        self.summary = QLabel()
        self.summary.setToolTip(
            "Smoothness score (built paths): surface share moved at the process speed x share of the"
            " cycle something moves x 0.9 per arm reconfiguration. Jerk is the 99th percentile over"
            " the samples (finite differences)."
        )
        self.summary.setWordWrap(True)
        self.summary.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.summary.setTextFormat(Qt.TextFormat.RichText)
        self.tabs.addTab(self.summary, "Summary")
        self.stops = QTableWidget(0, len(STOP_HEAD))
        self.stops.setHorizontalHeaderLabels(STOP_HEAD)
        self.stops.verticalHeader().setVisible(False)
        self.tabs.addTab(self.stops, "Stops")
        self.points = QTableWidget(0, len(POINT_HEAD))
        self.points.setHorizontalHeaderLabels(POINT_HEAD)
        self.points.verticalHeader().setVisible(False)
        self.points.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.points.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.points.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.points.setSortingEnabled(True)
        self.points.itemSelectionChanged.connect(self._point_selected)
        self.points.setToolTip("Select a point to see the robot reach it; the arrow keys step through.")
        self.tabs.addTab(self.points, "Points")
        jw = QWidget()
        jl = QVBoxLayout(jw)
        self.joints_note = QLabel("")
        self.joints_note.setWordWrap(True)
        jl.addWidget(self.joints_note)
        self._canvas = None
        self._jl = jl
        self.tabs.addTab(jw, "Joints")
        lay.addWidget(self.tabs, 1)
        row = QHBoxLayout()
        b = QPushButton("Export points (CSV)...")
        b.clicked.connect(lambda: self.export_csv())
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.refresh()

    # --- following the plan -----------------------------------------------------------------

    def set_summary_only(self, on: bool) -> None:
        """Quote mode: only the Summary tab."""
        for i in range(1, self.tabs.count()):
            self.tabs.setTabVisible(i, not on)
        if on:
            self.tabs.setCurrentIndex(0)

    def refresh(self) -> None:
        """Show the plan selected in the Plan list (the first if none), with its built paths."""
        doc = self.w.doc
        sol = res = None
        if doc is not None and doc.get("results"):
            sol, res = self.w.paths.selected_plan()
        self.sol, self.res, self._poses = sol, res, None
        self.w.view.show_highlight(None)
        if sol is None or res is None:
            self.title.setText("")
            self.summary.setText("Run a plan (Plan panel) to see its results here.")
            self._fill_points([])
            self.stops.setRowCount(0)
            self._show_joints(None)
            return
        pp = self.w.paths
        out = pp.out if pp.out is not None and pp.out.key == sol.key else None
        self.out = out
        cycle = out.cycle if out is not None else None
        s = rs.summary(doc, sol, res, cycle, "simulated" if out is not None else "")
        self.title.setText(f"<b>{sol.label or sol.key}</b>")
        motion = rs.smoothness(doc, out) if out is not None else None
        self.summary.setText(_summary_html(s, motion))
        self._fill_stops(rs.stop_rows(doc, sol, res, rs.stop_times(out) if out is not None else None))
        self._rows = rs.point_rows(doc, sol, res)
        self._fill_points(self._rows)
        self._show_joints(out)

    def _fill_stops(self, rows: list[dict]) -> None:
        t = self.stops
        t.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = (
                r["stop"],
                r["points"],
                ", ".join(r["configs"]),
                r["carrier"],
                "" if r["time_s"] is None else round(r["time_s"], 1),
            )
            for j, v in enumerate(vals):
                t.setItem(i, j, QTableWidgetItem(str(v)))
        t.resizeColumnsToContents()

    def _fill_points(self, rows: list[dict]) -> None:
        t = self.points
        t.blockSignals(True)
        t.setSortingEnabled(False)
        t.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, k in enumerate(rs.COLUMNS):
                it = _Num(str(r[k]))
                it.setData(Qt.ItemDataRole.UserRole, r[k])
                t.setItem(i, j, it)
        t.setSortingEnabled(True)
        t.resizeColumnsToContents()
        t.blockSignals(False)

    def row_of(self, pid: int) -> int:
        """The table row of point ``pid`` (after any sorting)."""
        for i in range(self.points.rowCount()):
            if self.points.item(i, 0).data(Qt.ItemDataRole.UserRole) == pid:
                return i
        return -1

    # --- stepping through the points -----------------------------------------------------------

    def _point_selected(self) -> None:
        rows = {i.row() for i in self.points.selectedItems()}
        if not rows or self.sol is None:
            return
        pid = self.points.item(min(rows), 0).data(Qt.ItemDataRole.UserRole)
        self.show_point(int(pid))

    def show_point(self, pid: int) -> None:
        """The robot at point ``pid``'s pose (from its stop), the point highlighted."""
        doc, view = self.w.doc, self.w.view
        p = next((x for x in doc.get("targets").points if x.id == pid), None)
        if p is None:
            return
        P = (doc.T_world_part() @ np.append(np.asarray(p.p, float), 1.0))[:3]
        view.show_highlight(P)
        r = (self.res or {}).get(pid)
        s = self.sol.assignment.get(pid)
        if r is None or r.q is None or s is None or r.status == "unreachable":
            self.w.say(f"Point {pid}: not reached ({r.reason if r is not None else 'not assigned'}).")
            return
        if self._poses is None:
            from doc.ghosts import stop_poses

            self._poses = stop_poses(doc, self.sol, self.res)
        st = self._poses[int(s)]
        view.show_sample(np.asarray(r.q, float), st.carrier or None, st.T_world_base)
        self.w.say(f"Point {pid}: stop {int(s) + 1}, clearance {1000 * r.clearance:.0f} mm.")

    # --- joints --------------------------------------------------------------------------------

    def _show_joints(self, out) -> None:
        if self._canvas is not None:
            self._canvas.setParent(None)
            self._canvas = None
        self.joint_lines = 0
        if out is None:
            self.joints_note.setText(
                "Build the paths of this plan (Paths panel) to see its joints over the cycle."
            )
            return
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure

        t, q, vel = rs.joint_series(out)
        r = self.w.doc.robot_model()
        fig = Figure(figsize=(5, 4), tight_layout=True)
        a1, a2 = fig.add_subplot(211), fig.add_subplot(212, sharex=fig.axes[0] if fig.axes else None)
        for j in range(q.shape[1]):
            (line,) = a1.plot(t, q[:, j], lw=1, label=f"J{j + 1}")
            a2.plot(t, vel[:, j], lw=1, color=line.get_color())
            if r is not None and j < len(r.lower):
                for lim in (r.lower[j], r.upper[j]):
                    a1.axhline(np.degrees(lim), color=line.get_color(), lw=0.6, ls=":")
            self.joint_lines += 1
        a1.set_ylabel("angle °")
        a2.set_ylabel("speed °/s")
        a2.set_xlabel("time s")
        a1.legend(fontsize=7, ncol=6, loc="upper center")
        self._canvas = FigureCanvasQTAgg(fig)
        self._jl.addWidget(self._canvas, 1)
        self.joints_note.setText("Dotted: each joint's limits.")

    # --- export --------------------------------------------------------------------------------

    def export_csv(self, path=None) -> bool:
        if not self._rows:
            self.w.say("Run a plan first.")
            return False
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Export points", "points.csv", "CSV (*.csv)")
            if not path:
                return False
        Path(path).write_text(rs.rows_csv(self._rows), encoding="utf-8")
        self.w.say(f"Points saved: {path}")
        return True


def _summary_html(s, motion: dict | None = None) -> str:
    rows = [
        ("Stops", f"{s.stops}"),
        ("Points reached", f"{s.reached} / {s.points} ({s.reach_pct:.1f} %)"),
        ("Arm configuration changes", f"{s.config_changes}"),
        (
            "Smallest clearance",
            "—" if not np.isfinite(s.min_clearance_mm) else f"{s.min_clearance_mm:.0f} mm",
        ),
        ("Smallest joint-limit margin", f"{s.min_limit_deg:.1f} °"),
        ("Lowest manipulability", f"{s.min_manip:.3f}"),
    ]
    if s.cycle:
        rows.append((f"Cycle time ({s.cycle_source})", f"{s.cycle.get('total', 0):.1f} s"))
        rows += [
            (f"&nbsp;&nbsp;{label}", f"{s.cycle[k]:.1f} s") for k, label in CYCLE_PARTS if s.cycle.get(k)
        ]
    else:
        rows.append(("Cycle time", "build the paths to simulate it"))
    if motion:  # review round 2026-12-02: how smoothly the built paths move
        m = motion
        rows += [
            ("Smoothness score", f"{m['score']:.0f} / 100"),
            ("&nbsp;&nbsp;Surface speed held", f"{m['surface_held_pct']:.0f} % ({m['surface_dips']} dips)"),
            ("&nbsp;&nbsp;Arm reconfigurations", f"{m['reconfigurations']}"),
            ("&nbsp;&nbsp;Time stopped", f"{m['stopped_s']:.1f} s"),
            (
                "&nbsp;&nbsp;Peak joint speed",
                f"{m['peak_speed_deg_s']:.0f} °/s ({m['peak_speed_pct']:.0f} % of its limit)",
            ),
            ("&nbsp;&nbsp;Joint jerk (99th pct)", f"{m['peak_jerk_deg_s3']:.0f} °/s³"),
        ]
    return (
        "<table cellspacing=4>"
        + "".join(f"<tr><td>{a}</td><td><b>{b}</b></td></tr>" for a, b in rows)
        + "</table>"
    )
