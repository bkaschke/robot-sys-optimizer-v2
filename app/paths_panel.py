"""The Paths & Programs panel (design phase 7): build the paths of a plan in a worker thread, play
them back on the robot, export robot programs and see the cycle time per stop. Built paths are not
saved; they are dropped when the plan or the targets change."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QElapsedTimer, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.path_view import PathView
from app.plan_panel import _Worker
from doc.paths import PathSettings, build_paths, targets_key, why_not_paths
from doc.programs import FORMAT_LABELS, KINDS, cycle_csv, cycle_table, export_program, program_format

FPS = 30


def _playback_checker(doc, out, progress):
    """The exact collision checker playback tints collisions with, made in the build job (phase
    17: made on the first collision sample it paused playback for seconds); None if no sample
    collides (made later if one is ever shown)."""
    if not any(s.issue == "collision" for s in out.plan.samples):
        return None
    from doc.plan import build_checker, sites

    progress("preparing playback", 1.0)
    r = doc.robot_model()
    return None if r is None else build_checker(doc, r, sites(doc))


class PathsPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.out = None
        self.out_doc = None  # the document the paths were built in (a changer part: its own tool)
        self._tkey = None  # the project's targets the paths belong to
        self._worker = None
        self.path_view = PathView(window.view)
        self._clock = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(int(1000 / FPS))
        self._timer.timeout.connect(self._tick)
        lay = QVBoxLayout(self)

        g = QGroupBox("Build")
        f = QFormLayout(g)
        self.step = QDoubleSpinBox()
        self.step.setRange(1, 500)
        self.step.setValue(20)
        self.step.setSuffix(" mm")
        self.step.setToolTip("Distance between path samples along the surface.")
        f.addRow("Sample step", self.step)
        self.home = QCheckBox("Home between stops")
        self.home.setChecked(True)
        self.drive = QCheckBox("Drive the carrier between stops")
        self.drive.setChecked(True)
        self.motion = QCheckBox("Check moves between samples")
        self.motion.setChecked(True)
        self.motion.setToolTip("Collision check of the arm sweeping between samples (slower).")
        for c in (self.home, self.drive, self.motion):
            f.addRow(c)
        f.addRow(self._advanced_box(window))
        row = QHBoxLayout()
        self.build_btn = QPushButton("Build paths")
        self.build_btn.setToolTip("Paths of the plan chosen in the Plan panel.")
        self.build_btn.clicked.connect(lambda: self.build())
        self.stop_btn = QPushButton("Cancel")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.cancel)
        row.addWidget(self.build_btn)
        row.addWidget(self.stop_btn)
        f.addRow(row)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        f.addRow(self.bar)
        self.status = QLabel()
        self.status.setWordWrap(True)
        f.addRow(self.status)
        lay.addWidget(g)
        from app.process_map_box import ProcessMapBox

        self.process_map = ProcessMapBox(window, self)  # pass / dwell map, the tool's footprint
        lay.addWidget(self.process_map)

        # playback: a bar under the 3D view (the window places ``playbar``), shown once paths exist
        from PySide6.QtWidgets import QWidget

        self.playbar = QWidget()
        self.playbar.setObjectName("playbar")
        col = QVBoxLayout(self.playbar)
        col.setContentsMargins(6, 2, 6, 3)
        col.setSpacing(1)
        row = QHBoxLayout()
        self.play_btn = QPushButton("Play")
        self.play_btn.setFixedWidth(70)
        self.play_btn.clicked.connect(self.toggle)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 0)
        self.slider.valueChanged.connect(self.go_to)
        self.speed = QComboBox()
        for x in (0.5, 1.0, 2.0, 5.0, 10.0):
            self.speed.addItem(f"{x:g}x", x)
        self.speed.setCurrentIndex(1)
        self.speed.setToolTip("Playback speed against the cycle time.")
        self.sample_info = QLabel()

        from app.timeline import Timeline

        col.addWidget(self.slider)  # the whole width: a timeline
        self.timeline = Timeline()
        self.timeline.jump.connect(self._jump)
        col.addWidget(self.timeline)
        self.back_btn = QPushButton("◀")
        self.back_btn.setToolTip("One sample back (hold to keep going).")
        self.fwd_btn = QPushButton("▶")
        self.fwd_btn.setToolTip("One sample on (hold to keep going).")
        for b, d in ((self.back_btn, -1), (self.fwd_btn, +1)):
            b.setFixedWidth(30)
            b.setAutoRepeat(True)
            b.setAutoRepeatInterval(60)
            b.clicked.connect(lambda _=False, d=d: self.step_by(d))
        self.loop = QCheckBox("Loop")
        self.loop.setToolTip("Start again at the end.")
        self.bar_build = QPushButton("Build paths")
        self.bar_build.setToolTip("Build the selected plan's paths (Paths panel settings) to play them.")
        self.bar_build.clicked.connect(lambda: self.bar_build_paths())
        row.addWidget(self.back_btn)
        row.addWidget(self.play_btn)
        row.addWidget(self.fwd_btn)
        row.addWidget(self.speed)
        row.addWidget(self.loop)
        row.addWidget(self.bar_build)
        row.addWidget(self.sample_info, 1)
        col.addLayout(row)
        self.playbar.setVisible(False)

        g = QGroupBox("Program and cycle time")
        v = QVBoxLayout(g)
        row = QHBoxLayout()
        self.fmt = QComboBox()
        for k, label in FORMAT_LABELS.items():
            self.fmt.addItem(label, k)
        b = QPushButton("Export program...")
        b.clicked.connect(lambda: self.export_program())
        row.addWidget(self.fmt, 1)
        row.addWidget(b)
        v.addLayout(row)
        self.table = QTableWidget(0, len(KINDS) + 2)
        self.table.setHorizontalHeaderLabels(["Stop", *[k.capitalize() for k in KINDS], "Total (s)"])
        self.table.verticalHeader().setVisible(False)
        v.addWidget(self.table, 1)
        row = QHBoxLayout()
        b = QPushButton("Export CSV...")
        b.clicked.connect(lambda: self.export_csv())
        row.addWidget(b)
        b = QPushButton("Export user frames...")
        b.setToolTip(
            "Robot base to part frame at each stop of the chosen plan, in the robot's own format "
            "(UR x y z rx ry rz, FANUC X Y Z W P R) plus the rotation matrix: teach these as user frames."
        )
        b.clicked.connect(lambda: self.export_user_frames())
        row.addWidget(b)
        v.addLayout(row)
        lay.addWidget(g, 1)
        self._enable()

    @property
    def doc(self):
        return self.w.doc

    def _enable(self) -> None:
        """The bar is there whenever there is a plan; it plays once the paths are built."""
        on = self.out is not None
        doc = getattr(self.w, "doc", None)
        plan = doc is not None and bool(doc.get("results"))
        for wdg in (self.slider, self.play_btn, self.back_btn, self.fwd_btn, self.timeline):
            wdg.setEnabled(on)
        self.bar_build.setVisible(plan and not on)
        if not on:
            self.timeline.set_data()
            self.sample_info.setText("Build the paths to play them." if plan else "")
        self.playbar.setVisible(on or plan)

    def step_by(self, d: int) -> None:
        """``d`` samples on (or back)."""
        if self.out is not None:
            self.pause()
            self.go_to(self.slider.value() + d)

    def _jump(self, t: float) -> None:
        if self.out is not None:
            self.go_to(int(np.searchsorted(self.out.times, t)))

    def bar_build_paths(self, block: bool = False) -> bool:
        return self.build(block=block)

    def _advanced_box(self, window):
        g = QGroupBox("Advanced")
        f = QFormLayout(g)
        self.adv_spin = QCheckBox("Free tool spin where the group allows it")
        self.adv_spin.setChecked(True)
        self.adv_spin.setToolTip("Turn the tool about its axis along a run to keep the joints in range.")
        self.adv_smooth = QCheckBox("Smooth the joint path")
        self.adv_smooth.setChecked(True)
        f.addRow(self.adv_spin)
        f.addRow(self.adv_smooth)
        self.adv_shortcut = QCheckBox("Shortcut chained joint moves")
        self.adv_shortcut.setChecked(True)
        self.adv_shortcut.setToolTip(
            "Between two surface runs of a stop, straight joint moves replace detours wherever they\n"
            "are collision-free (the tool still backs off and approaches along its axis)."
        )
        f.addRow(self.adv_shortcut)
        self.adv_order = QComboBox()
        self.adv_order.addItem("Pattern order", "pattern")
        self.adv_order.addItem("Shortest tour (GTSP)", "gtsp")
        self.adv_order.setToolTip(
            "Order of the groups at a stop: as the patterns give, or the shortest tour."
        )
        f.addRow("Point order", self.adv_order)
        self.adv_between = QComboBox()
        self.adv_between.addItem("Direct (planned joint move)", "direct")
        self.adv_between.addItem("Via home", "home")
        f.addRow("Between groups", self.adv_between)
        self.adv_timing = QComboBox()
        self.adv_timing.addItem("Time-optimal (TOPP)", "topp")
        self.adv_timing.addItem("Trapezoid profile", "trapezoid")
        self.adv_timing.setToolTip("How the cycle time is computed along each run.")
        f.addRow("Timing", self.adv_timing)
        self.adv_jump = QDoubleSpinBox()
        self.adv_jump.setRange(1, 180)
        self.adv_jump.setValue(20)
        self.adv_jump.setSuffix(" °")
        self.adv_jump.setToolTip("Largest joint change between samples before a run is split.")
        f.addRow("Joint jump limit", self.adv_jump)
        self.adv_lift = QDoubleSpinBox()
        self.adv_lift.setRange(0, 500)
        self.adv_lift.setValue(30)
        self.adv_lift.setSuffix(" mm")
        f.addRow("Lift between runs", self.adv_lift)
        self.adv_coordinated = QCheckBox("Coordinated motion (rail / gantry moves while working)")
        self.adv_coordinated.setToolTip(
            "Instead of stop-and-go: one pass per face with the carrier following the tool and the arm "
            "doing the rest. Rails and gantries only."
        )
        f.addRow(self.adv_coordinated)
        self.adv = window.advanced_only(g)
        return g

    def settings(self) -> PathSettings:
        s = PathSettings(
            step_mm=self.step.value(),
            home=self.home.isChecked(),
            drive=self.drive.isChecked(),
            motion_check=self.motion.isChecked(),
        )
        if not self.w.advanced:
            return s
        import dataclasses

        return dataclasses.replace(
            s,
            spin_opt=self.adv_spin.isChecked(),
            smooth=self.adv_smooth.isChecked(),
            shortcut=self.adv_shortcut.isChecked(),
            order=self.adv_order.currentData(),
            between=self.adv_between.currentData(),
            timing=self.adv_timing.currentData(),
            jump_deg=self.adv_jump.value(),
            lift_mm=self.adv_lift.value(),
            coordinated=self.adv_coordinated.isChecked(),
        )

    def selected_plan(self):
        sols = self.doc.get("results") if self.doc is not None else []
        if not sols:
            return None, None
        rows = {i.row() for i in self.w.plan.table.selectedItems()}
        sol = sols[min(rows)] if rows and min(rows) < len(sols) else sols[0]
        return sol, self.w.plan.point_results.get(sol.key)

    # --- build ----------------------------------------------------------------------------------

    def build(self, block: bool = False, settings=None) -> bool:
        """Build the selected plan's paths; ``settings``: PathSettings (None: the panel's)."""
        doc = self.doc
        if doc is None:
            self.w.say("Open a project first.")
            return False
        sol, res = self.selected_plan()
        reason = why_not_paths(doc, sol, res)
        if reason:
            self.w.say(reason)
            self.status.setText(reason)
            return False
        settings = settings if settings is not None else self.settings()
        part = self.doc_for(sol)
        self._pending = (part, targets_key(doc))

        def job(progress, cancelled):
            out = build_paths(part, sol, res, settings, lambda f: progress("building paths", f), cancelled)
            return out, _playback_checker(part, out, progress)

        self.pause()
        self.w.busy("Building paths...", 0.0, paint=True)
        if block:
            self._finished(job(self._progress, lambda: False))
            return True
        self._worker = _Worker(job)
        self._worker.progress.connect(self._progress)
        self._worker.finished_ok.connect(self._finished)
        self._worker.failed.connect(self._failed)
        self.build_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.status.setText("Building paths…")
        self._worker.start()
        return True

    def cancel(self) -> None:
        if self._worker is not None:
            self._worker.cancel = True
            self.status.setText("Cancelling…")

    def _progress(self, msg: str, f: float) -> None:
        self.bar.setValue(int(1000 * max(0.0, min(1.0, f))))
        self.status.setText(f"{msg} {100 * f:.0f} %")
        self.w.busy(f"Building paths: {msg}", f)

    def _done(self) -> None:
        self.build_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self._worker = None
        self.w.idle()

    def _failed(self, msg: str) -> None:
        self._done()
        text = "Cancelled." if "Cancelled" in msg else f"Path build failed: {msg}"
        self.status.setText(text)
        self.w.say(text)

    def doc_for(self, sol):
        """The document to build ``sol`` in: a tool changer part is built with its own tool."""
        tool = (sol.provenance or {}).get("tool")
        own = self.doc.get("tool")
        if not tool or own is None or tool == own.name:
            return self.doc
        from doc.changer import with_tool

        by_id = {p.id: p.group for p in self.doc.get("targets").points}
        groups = sorted({by_id[int(i)] for i in sol.assignment if int(i) in by_id})
        return with_tool(self.doc, tool, groups)

    def _finished(self, result) -> None:
        out, chk = result
        self._done()
        part, tkey = getattr(self, "_pending", (self.doc, None))
        if self.doc is None or tkey != targets_key(self.doc):
            self.status.setText("The targets changed while building: build again.")
            return
        self.out, self.out_doc, self._tkey = out, part, tkey
        self._chk = chk  # made in the build job when playback will show a collision
        self.bar.setValue(1000)
        counts = {k: v for k, v in out.plan.counts().items() if v}
        issues = ", ".join(f"{v} {k}" for k, v in counts.items()) or "no issues"
        text = f"{len(out.plan.samples)} samples, {issues}; cycle time {out.cycle['total']:.0f} s."
        if out.home_note:
            text += f" {out.home_note}"
        self.status.setText(text)
        self.w.say(text)
        fmt = program_format(part)
        if fmt is not None:
            self.fmt.setCurrentIndex(self.fmt.findData(fmt))
        self._draw_path()
        self._fill_table()
        self.w.plan._overlays()  # coverage follows the tool path now
        self.process_map.reset()  # the process map of the new paths
        if getattr(self.w, "results", None) is not None:
            self.w.results.refresh()  # simulated cycle time and joint plots
        self.w.quote.refresh()  # the Quote's Paths step and cycle time
        self.slider.blockSignals(True)
        self.slider.setRange(0, len(out.plan.samples) - 1)
        self.slider.setValue(0)
        self.slider.blockSignals(False)
        self._enable()
        shown = getattr(self.w.plan, "_shown", None)
        sols = self.doc.get("results")
        colors = shown[1] if shown and shown[0] < len(sols) and sols[shown[0]].key == out.key else None
        self.timeline.set_data(out.times, out.plan.samples, colors)
        self.go_to(0)

    def _draw_path(self) -> None:
        runs = []
        for st in self.out.plan.stations:
            P = [s.T_part_tcp[:3, 3] for s in st.samples if s.kind in ("", "lift", "retreat")]
            if P:
                runs.append(np.array(P))
        m = self.out_doc.part_mesh()
        self.path_view.visible = self.doc.get("view").show_paths if self.doc is not None else True
        self.path_view.show(runs, float(np.linalg.norm(m.extents)) if m is not None else 1.0)
        self._tree()

    def _tree(self) -> None:
        tree = getattr(self.w, "tree", None)
        if tree is not None:
            tree.rebuild()  # the "Paths" row comes and goes with the paths

    def _fill_table(self) -> None:
        rows = cycle_table(self.out_doc, self.out)
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for c, key in enumerate(("stop", *KINDS, "total")):
                v = r[key]
                self.table.setItem(i, c, QTableWidgetItem(v if isinstance(v, str) else f"{v:.1f}"))
        self.table.resizeColumnsToContents()

    def document_changed(self, item: str | None = None) -> None:
        """Drop the paths when their plan or targets are gone."""
        if self.out is None:
            self._enable()  # a plan made or removed: the bar offers to build its paths
            return
        doc = self.doc
        keys = {s.key for s in doc.get("results")} if doc is not None else set()
        if doc is None or self.out.key not in keys or self._tkey != targets_key(doc):
            self.clear()
            return
        home = doc.home_q()
        built = getattr(self.out, "home_q", None)
        if item == "robot" and built is not None and home is not None and not np.allclose(built, home):
            self.clear()  # GitHub #15: the plans stay, the paths were built for the old home
            self.w.say("Paths cleared: the home position changed. Build them again.")

    def clear(self) -> None:
        self.pause()
        self.out = self.out_doc = self._tkey = None
        self._chk = None
        self.w.view.set_collision()
        had = bool(self.path_view.actors)
        self.path_view.clear()
        if had:
            self._tree()
        self.table.setRowCount(0)
        self.slider.blockSignals(True)
        self.slider.setRange(0, 0)
        self.slider.blockSignals(False)
        self.sample_info.setText("")
        self.status.setText("")
        self._enable()
        self.w.view.show_sample(None, None, None)
        self.process_map.reset()

    # --- playback -------------------------------------------------------------------------------

    def go_to(self, i: int) -> None:
        if self.out is None:
            return
        samples = self.out.plan.samples
        i = int(max(0, min(i, len(samples) - 1)))
        s = samples[i]
        st = next(x for x in self.out.plan.stations if x.station == s.station)
        T = s.T_world_base if s.T_world_base is not None else st.T_world_base
        carrier = s.carrier if s.carrier is not None else st.carrier
        self.w.view.show_sample(s.q, carrier or None, T)
        hit = self._show_collision(s, T) if s.issue == "collision" else ""
        if not hit:
            self.w.view.set_collision()
        t = self.out.times[i] if i < len(self.out.times) else 0.0
        self.sample_info.setText(
            f"stop {st.station + 1} · {t:.1f} s" + (f" · {hit or s.issue}" if s.issue else "")
        )
        if self.slider.value() != i:
            self.slider.blockSignals(True)
            self.slider.setValue(i)
            self.slider.blockSignals(False)
        self.process_map.update_to(i)  # the part painted up to here

    def _checker(self):
        """The exact collision checker of the built paths' cell (made once, on the first collision
        shown)."""
        if getattr(self, "_chk", None) is None and self.out_doc is not None:
            from doc.plan import build_checker, sites

            r = self.out_doc.robot_model()
            self._chk = None if r is None else build_checker(self.out_doc, r, sites(self.out_doc))
        return getattr(self, "_chk", None)

    def _show_collision(self, s, T) -> str:
        """Tint what collides at sample ``s`` red; returns "collision: a / b" or "" (nothing found)."""
        chk = self._checker()
        if chk is None or s.q is None:
            return ""
        try:
            chk.set_base(np.asarray(T, float))
            sc = chk.scene  # core.collision scene: the named shapes
            pairs = sc.colliding_pairs(np.asarray(s.q, float), s.tcp)
        except Exception:  # noqa: BLE001 - a display aid: never break playback
            return ""
        if not pairs:
            return ""
        by_name = {g.name: (gid, g) for gid, g in enumerate(sc.gm.geometryObjects)}
        joints, tool, carrier = set(), False, False
        for name in {n for pair in pairs for n in pair}:
            gid, g = by_name[name]
            if gid in sc.tool_ids or name.startswith("tool_"):
                tool = True
            elif name.startswith("carrier_"):
                carrier = True
            elif gid in sc.robot_ids or name.startswith("hose_"):
                joints.add(int(g.parentJoint))
        self.w.view.set_collision(joints, tool, carrier)

        def nice(n: str) -> str:
            for pre in ("stayout_", "carrier_", "tool_"):
                if n.startswith(pre):
                    return n[len(pre) :] + (" (stay-out)" if pre == "stayout_" else "")
            return n

        a, b = pairs[0]
        more = f" +{len(pairs) - 1}" if len(pairs) > 1 else ""
        return f"collision: {nice(a)} / {nice(b)}{more}"

    def toggle(self) -> None:
        if self._timer.isActive():
            self.pause()
            return
        if self.out is None:
            return
        i = self.slider.value()
        if i >= len(self.out.plan.samples) - 1:
            i = 0
        self._clock = self.out.times[i]
        self._wall = QElapsedTimer()
        self._wall.start()
        self._timer.start()
        self.play_btn.setText("Pause")

    def pause(self) -> None:
        self._timer.stop()
        self.play_btn.setText("Play")

    def _tick(self) -> None:
        times = self.out.times if self.out is not None else []
        if not times:
            self.pause()
            return
        # by the wall clock: a slow PC skips samples instead of playing slower than the cycle
        wall = getattr(self, "_wall", None)
        dt = wall.restart() / 1000 if wall is not None and wall.isValid() else 1 / FPS
        self._clock += self.speed.currentData() * min(dt, 0.5)
        i = int(np.searchsorted(times, self._clock))
        if i >= len(times) - 1:
            if self.loop.isChecked():
                self._clock = times[0]
                self.go_to(0)
                return
            self.go_to(len(times) - 1)
            self.pause()
            return
        self.go_to(i)

    # --- exports --------------------------------------------------------------------------------

    def _folder(self, folder, title: str) -> Path | None:
        if folder is not None:
            return Path(folder)
        doc = self.doc
        if doc.folder is not None and not self.w.is_example:
            return doc.folder / "programs"
        d = QFileDialog.getExistingDirectory(self, title)
        return Path(d) if d else None

    def export_program(self, folder: Path | None = None) -> Path | None:
        if self.out is None:
            self.w.say("Build the paths first.")
            return None
        folder = self._folder(folder, "Folder for the program")
        if folder is None:
            return None
        try:
            path = export_program(self.out_doc, self.out, self.fmt.currentData(), folder)
        except ValueError as e:
            self.w.say(f"Cannot write the program: {e}")
            return None
        self.w.say(f"Program written: {path}")
        return path

    def export_user_frames(self, folder: Path | None = None) -> Path | None:
        from doc.paths import user_frames_csv

        sol, _ = self.selected_plan()
        if sol is None or self.doc.project.part is None:
            self.w.say("Run a plan first.")
            return None
        folder = self._folder(folder, "Folder for the user frames CSV")
        if folder is None:
            return None
        folder.mkdir(parents=True, exist_ok=True)
        text, conv = user_frames_csv(self.doc, sol)
        path = folder / "userframes.csv"
        path.write_text(text, encoding="utf-8")
        self.w.say(f"User frames ({conv}) written: {path}")
        return path

    def export_csv(self, folder: Path | None = None) -> Path | None:
        if self.out is None:
            self.w.say("Build the paths first.")
            return None
        folder = self._folder(folder, "Folder for the cycle time CSV")
        if folder is None:
            return None
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "cycle_time.csv"
        path.write_text(cycle_csv(cycle_table(self.out_doc, self.out)), encoding="utf-8")
        self.w.say(f"Cycle time written: {path}")
        return path
