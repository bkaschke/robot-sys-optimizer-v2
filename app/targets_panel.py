"""The Targets panel (design phase 3): make a target group from the selected surface, keep its
generator (a feature, ``doc.targets``) and re-run it when a setting changes, edit points by hand,
choose the group's path pattern and preview the path.

Every change is one undo step: *Generate*, a setting change (held arrows / typing merge until the
field is left), a point added, a delete stroke.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.path_view import OFFSET_M, PathView
from app.undo import QtCommand
from core.patterns import CORNERS, PATTERNS, PatternSettings, order_points
from core.schema import TargetGroup, Targets
from core.targets import append_points
from doc.commands import SetItem, SetItems
from doc.targets import LABELS, METHOD_FIELDS, METHODS, GroupFeature, delete_group, regenerate

FIELDS = {  # name: (label, suffix, lo, hi, step, tooltip)
    "row_mm": ("Row spacing", " mm", 1, 5000, 10, "Distance between rows of points."),
    "col_mm": ("Point spacing", " mm", 1, 5000, 10, "Distance between points along a row."),
    "spacing_mm": ("Spacing", " mm", 1, 5000, 10, "Distance between neighbouring points."),
    "stepover_mm": ("Line spacing", " mm", 1, 5000, 10, "Distance between raster lines."),
    "inset_mm": (
        "Edge inset",
        " mm",
        0,
        1000,
        5,
        "Leave out points this close to the edge of the selection.",
    ),
    "angle_deg": ("Row direction", " °", -180, 180, 5, "Rotate the rows on the surface."),
}


class TargetsPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.path_view = PathView(window.view)
        self._edit = 0
        self._loading = False
        lay = QVBoxLayout(self)
        self._lay = lay
        self.tool_buttons: dict = {}

        g = QGroupBox("Group")
        gl = QHBoxLayout(g)
        self.group = QComboBox()
        self.group.setToolTip("The target group the settings below belong to.")
        self.group.currentIndexChanged.connect(self._group_changed)
        gl.addWidget(self.group, 1)
        b = QPushButton("New")
        b.setToolTip("Start a new group (select a surface, then Generate).")
        b.clicked.connect(self.new_group)
        gl.addWidget(b)
        b = QPushButton("Delete")
        b.clicked.connect(self.delete_current)
        gl.addWidget(b)
        lay.addWidget(g)

        g = QGroupBox("Points on the selected surface")
        form = QFormLayout(g)
        self.method = QComboBox()
        for m in METHODS:
            self.method.addItem(LABELS[m], m)
        self.method.currentIndexChanged.connect(self._method_changed)
        form.addRow("Method", self.method)
        self.fields: dict[str, QDoubleSpinBox] = {}
        self._rows: dict[str, tuple] = {}
        defaults = GroupFeature()
        for key, (label, suffix, lo, hi, step, tip) in FIELDS.items():
            s = QDoubleSpinBox()
            s.setRange(lo, hi)
            s.setSingleStep(step)
            s.setDecimals(1)
            s.setSuffix(suffix)
            s.setToolTip(tip)
            s.setKeyboardTracking(False)
            s.setValue(getattr(defaults, key))
            s.valueChanged.connect(lambda _v, k=key: self._field_changed(k))
            s.editingFinished.connect(self._finished)
            lab = QLabel(label)
            form.addRow(lab, s)
            self.fields[key] = s
            self._rows[key] = (lab, s)
        self.gen = QPushButton("Generate")
        self.gen.setToolTip("Make the group's points on the selected surface (replaces its points).")
        self.gen.clicked.connect(self.generate)
        form.addRow(self.gen)
        lay.addWidget(g)

        self._advanced_boxes(window, lay)

        g = QGroupBox("Path")
        form = QFormLayout(g)
        self.pattern = QComboBox()
        self.pattern.addItems(PATTERNS)
        self.pattern.setToolTip("Order in which the group's points are visited.")
        self.pattern.currentTextChanged.connect(self._pattern_changed)
        form.addRow("Pattern", self.pattern)
        self.angle = QDoubleSpinBox()
        self.angle.setRange(-180, 180)
        self.angle.setSuffix(" °")
        self.angle.valueChanged.connect(lambda _v: self.update_path())
        form.addRow("Direction", self.angle)
        self.corner = QComboBox()
        self.corner.addItems(CORNERS)
        self.corner.currentTextChanged.connect(lambda _t: self.update_path())
        form.addRow("Start corner", self.corner)
        self.show_path = QCheckBox("Show path")
        self.show_path.toggled.connect(lambda _on: self.update_path())
        form.addRow(self.show_path)
        lay.addWidget(g)
        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        lay.addStretch(1)
        self._show_method_fields()

    def _advanced_boxes(self, window, lay) -> None:
        """Group tolerances and mesh refinement (Advanced mode)."""
        g = QGroupBox("Group tolerances")
        f = QFormLayout(g)
        self.tol_spin = QDoubleSpinBox()
        self.tol_spin.setRange(-1, 180)
        self.tol_spin.setSpecialValueText("free")
        self.tol_spin.setSuffix(" °")
        self.tol_spin.setKeyboardTracking(False)
        self.tol_spin.setToolTip("How far the tool may turn about its own axis (±); 'free' = any turn.")
        f.addRow("Spin ±", self.tol_spin)
        self.tol_tilt = QDoubleSpinBox()
        self.tol_tilt.setRange(0, 90)
        self.tol_tilt.setSuffix(" °")
        self.tol_tilt.setKeyboardTracking(False)
        self.tol_tilt.setToolTip("How far the tool axis may lean away from the surface normal.")
        f.addRow("Tilt up to", self.tol_tilt)
        self.tol_standoff = QDoubleSpinBox()
        self.tol_standoff.setRange(-500, 500)
        self.tol_standoff.setSuffix(" mm")
        self.tol_standoff.setKeyboardTracking(False)
        self.tol_standoff.setToolTip("Distance of the tool centre point above the surface.")
        f.addRow("Standoff", self.tol_standoff)
        self.tol_tcps = QLineEdit()
        self.tol_tcps.setPlaceholderText("any TCP")
        self.tol_tcps.setToolTip("TCP names allowed for this group, comma separated (empty: any).")
        f.addRow("TCPs", self.tol_tcps)
        for s in (self.tol_spin, self.tol_tilt, self.tol_standoff):
            s.valueChanged.connect(lambda _v: None if self._loading else self.set_tolerances())
        self.tol_tcps.editingFinished.connect(lambda: None if self._loading else self.set_tolerances())
        self.tol_box = window.advanced_only(g)
        lay.addWidget(g)
        g = QGroupBox("Refine part mesh")
        f = QFormLayout(g)
        self.refine_edge = QDoubleSpinBox()
        self.refine_edge.setRange(1, 1000)
        self.refine_edge.setValue(20)
        self.refine_edge.setSuffix(" mm")
        f.addRow("Max edge length", self.refine_edge)
        b = QPushButton("Refine mesh")
        b.setToolTip(
            "Splits the part's triangles until no edge is longer than this: the shape stays, picking "
            "and brushes work on the finer mesh. Saved as a new STL in the project."
        )
        b.clicked.connect(lambda: self.refine_mesh(self.refine_edge.value()))
        f.addRow(b)
        self.refine_box = window.advanced_only(g)
        lay.addWidget(g)

    def _load_tolerances(self) -> None:
        name = self.current_group()
        groups = {g.name: g for g in self.doc.get("targets").groups} if self.doc else {}
        g = groups.get(name)
        self.tol_box.setEnabled(g is not None)
        if g is None:
            return
        was = self._loading
        self._loading = True
        try:
            spin = g.spin_deg
            self.tol_spin.setValue(
                -1
                if spin == "free"
                else float(spin if not isinstance(spin, tuple) else max(abs(spin[0]), abs(spin[1])))
            )
            self.tol_tilt.setValue(g.tilt_deg)
            so = g.standoff_m
            self.tol_standoff.setValue((so if not isinstance(so, tuple) else so[0]) * 1000)
            self.tol_tcps.setText(", ".join(g.tcps))
        finally:
            self._loading = was

    def set_tolerances(self, **kw) -> bool:
        """The current group's tolerances (GUI units; any not given are read from the fields)."""
        from doc.part_refine import set_tolerances, with_group

        doc, name = self.doc, self.current_group()
        groups = {g.name: g for g in doc.get("targets").groups} if doc else {}
        if name not in groups:
            return False
        vals = dict(
            spin_deg=self.tol_spin.value(),
            tilt_deg=self.tol_tilt.value(),
            standoff_mm=self.tol_standoff.value(),
            tcps=[t.strip() for t in self.tol_tcps.text().split(",") if t.strip()],
        )
        vals.update(kw)
        try:
            g = set_tolerances(groups[name], **vals)
        except ValueError as e:
            self.w.say(f"Not changed: {e}")
            return False
        if g == groups[name]:
            return False
        self._push(SetItem(doc, "targets", with_group(doc.get("targets"), g), f"{name}: tolerances"))
        return True

    def refine_mesh(self, max_edge_mm: float) -> bool:
        import tempfile

        from doc.commands import SetItems
        from doc.part_refine import refine_part

        doc = self.doc
        if doc is None:
            return False
        root = doc.folder if doc.folder is not None else Path(tempfile.mkdtemp(prefix="rso2_part_"))
        try:
            part, feats = refine_part(doc, max_edge_mm / 1000, root)
        except ValueError as e:
            self.w.say(str(e))
            return False
        n0 = len(doc.part_mesh().faces)
        self._push(SetItems(doc, {"part": part, "features": feats}, f"Refine part mesh ({max_edge_mm:g} mm)"))
        self.w.say(f"Part refined: {n0:,} to {len(doc.part_mesh().faces):,} triangles.")
        return True

    # --- document ---------------------------------------------------------------------------

    def add_tool_buttons(self, actions: dict) -> None:
        """The mouse tools that edit the selection and the points, on the window's mode actions
        (one checked at a time with Orbit / Face on the toolbar)."""
        from PySide6.QtWidgets import QGridLayout, QSizePolicy, QToolButton

        from app.pick_tools import HINTS

        g = QGroupBox("Edit on the part (mouse tools)")
        grid = QGridLayout(g)
        names = (
            "Brush +",
            "Fill +",
            "Add point",
            "Brush −",
            "Fill −",
            "Delete points",
            "Select points",
            "Brush points",
        )
        for i, name in enumerate(names):
            b = QToolButton()
            b.setDefaultAction(actions[name])
            b.setToolTip(HINTS.get(name, name))
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            grid.addWidget(b, i // 3, i % 3)
            self.tool_buttons[name] = b
        d = QToolButton()  # GitHub #3: delete the targets picked with Select / Brush points
        d.setDefaultAction(self.w.delete_action)
        d.setText("Delete selected")
        d.setToolTip("Delete the selected targets (Delete key); one undo step.")
        d.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        grid.addWidget(d, len(names) // 3, len(names) % 3)
        self.tool_buttons["Delete selected"] = d
        self._lay.insertWidget(0, g)

    @property
    def doc(self):
        return self.w.doc

    def _push(self, cmd) -> None:
        self.w.undo_stack.push(QtCommand(cmd))

    def refresh(self) -> None:
        """Re-read the groups (after any change to targets / features)."""
        if self.doc is None:
            return
        cur = self.current_group()
        names = [g.name for g in self.doc.get("targets").groups]
        pending = cur if cur and cur not in names and self.group.findText(cur) >= 0 else None
        self._loading = True
        self.group.clear()
        self.group.addItems(names + ([pending] if pending else []))
        if cur and self.group.findText(cur) >= 0:
            self.group.setCurrentText(cur)
        self._loading = False
        self._load_group()
        self.update_path()

    def current_group(self) -> str | None:
        return self.group.currentText() or None

    def select_group(self, name: str) -> None:
        if self.group.findText(name) >= 0:
            self.group.setCurrentText(name)

    def _feature(self) -> GroupFeature | None:
        name = self.current_group()
        return None if self.doc is None or name is None else self.doc.get("features").get(name)

    def _group_changed(self, *_a) -> None:
        if not self._loading:
            self._load_group()
            self.update_path()

    def _load_group(self) -> None:
        """Show the current group's generator settings and its selection."""
        f = self._feature()
        name = self.current_group()
        self._loading = True
        if f is not None:
            self.method.setCurrentIndex(self.method.findData(f.method))
            for k, s in self.fields.items():
                s.setValue(getattr(f, k))
            self.w.tools.set_selection(f.faces)
        tg = {g.name: g for g in self.doc.get("targets").groups} if self.doc else {}
        if name in tg:
            self.pattern.setCurrentText(tg[name].pattern or "Zigzag")
        self._loading = False
        self._load_tolerances()
        self._show_method_fields()
        frozen = name is not None and name in tg and f is None
        n = sum(1 for p in self.doc.get("targets").points if p.group == name) if self.doc else 0
        self.say_info(
            f"{name}: {n} points"
            + (" (frozen: made without a generator; Generate replaces them)" if frozen else "")
            if name
            else "Select a surface, then New and Generate."
        )

    def say_info(self, text: str) -> None:
        self._info_text = text
        self.info.setText(text)

    def _show_method_fields(self) -> None:
        used = METHOD_FIELDS[self.method.currentData() or "grid"]
        for k, (lab, s) in self._rows.items():
            lab.setVisible(k in used)
            s.setVisible(k in used)

    def _method_changed(self, *_a) -> None:
        """The user picked another method: show its fields; re-run an existing group's generator."""
        self._show_method_fields()
        if not self._loading and self._feature() is not None:
            self._regenerate_with(method=self.method.currentData())

    # --- making groups ----------------------------------------------------------------------

    def new_group(self, name: str | None = None) -> str:
        names = {g.name for g in self.doc.get("targets").groups} if self.doc else set()
        k = 1
        while f"group {k}" in names:
            k += 1
        name = name or f"group {k}"
        self._loading = True
        self.group.addItem(name)
        self.group.setCurrentText(name)
        self._loading = False
        self.say_info(f"{name}: select a surface, then Generate.")
        return name

    def _settings(self) -> dict:
        return {"method": self.method.currentData(), **{k: s.value() for k, s in self.fields.items()}}

    def generate(self) -> bool:
        """Make the current group's points on the current selection (one undo step)."""
        if self.doc is None or self.doc.project.part is None:
            self.w.say("Import a part first (File ▸ Import part).")
            return False
        name = self.current_group() or self.new_group()
        sel = sorted(self.w.tools.selected)
        face_of = self.doc.part_faces()
        brep = sorted({int(face_of[i]) for i in sel}) if face_of is not None else []
        old = self._feature()
        keep = {"added": old.added, "removed": old.removed} if old is not None else {}
        feature = GroupFeature(faces=sel, brep_faces=brep, **self._settings(), **keep)
        return self._apply(name, feature, f"Generate {name}")

    def _apply(self, name: str, feature: GroupFeature, text: str, merge: str | None = None) -> bool:
        try:
            targets, features = regenerate(self.doc, name, feature)
        except ValueError as e:
            self.w.say(str(e))
            return False
        self._push(SetItems(self.doc, {"targets": targets, "features": features}, text, merge))
        n = sum(1 for p in targets.points if p.group == name)
        self.w.say(f"{name}: {n} points")
        return True

    def _field_changed(self, key: str) -> None:
        if self._loading or self._feature() is None:
            return
        self._regenerate_with(**{key: self.fields[key].value()})

    def _regenerate_with(self, **changes) -> None:
        f = self._feature()
        name = self.current_group()
        new = f.model_copy(update=changes)
        key = next(iter(changes))
        self._apply(
            name,
            GroupFeature.model_validate(new.model_dump()),
            f"Change {name}",
            f"regen-{name}-{key}-{self._edit}",
        )

    def _finished(self) -> None:
        self._edit += 1

    def delete_current(self) -> None:
        name = self.current_group()
        if self.doc is None or name is None:
            return
        if name not in {g.name for g in self.doc.get("targets").groups}:  # not made yet
            self.group.removeItem(self.group.currentIndex())
            return
        targets, features = delete_group(self.doc, name)
        self._push(SetItems(self.doc, {"targets": targets, "features": features}, f"Delete {name}"))

    def rename_dialog(self) -> None:
        name, ok = QInputDialog.getText(self, "New group", "Name")
        if ok and name.strip():
            self.new_group(name.strip())

    # --- hand edits ---------------------------------------------------------------------------

    def add_point(self, p, n) -> None:
        name = self.current_group()
        if self.doc is None or name is None:
            self.w.say("Make or pick a target group first (Targets panel ▸ New).")
            return
        f = self._feature()
        if f is not None:
            added = [*f.added, (tuple(map(float, p)), tuple(map(float, n)))]
            self._apply(name, f.model_copy(update={"added": added}), f"Add point to {name}")
            return
        t = self.doc.get("targets")
        if name not in {g.name for g in t.groups}:
            t = Targets(groups=[*t.groups, TargetGroup(name=name)], points=t.points)
        self._push(
            SetItem(self.doc, "targets", append_points(t, p[None], n[None], name), f"Add point to {name}")
        )

    def delete_points(self, p, radius, n, stroke) -> None:
        name = self.current_group()
        if self.doc is None or name is None:
            return
        pts = [q for q in self.doc.get("targets").points if q.group == name]
        P = np.array([q.p for q in pts]).reshape(-1, 3)
        hit = np.flatnonzero(np.linalg.norm(P - np.asarray(p), axis=1) <= max(radius, 1e-6)) if len(P) else []
        if len(hit) == 0:
            return
        merge = f"delete-{name}-{stroke}"
        f = self._feature()
        if f is not None:
            gone = [tuple(map(float, P[i])) for i in hit]
            added = [a for a in f.added if not any(np.allclose(a[0], g) for g in gone)]
            removed = [*f.removed, *[g for g in gone if not any(np.allclose(a[0], g) for a in f.added)]]
            self._apply(
                name,
                f.model_copy(update={"added": added, "removed": removed}),
                f"Delete points of {name}",
                merge,
            )
            return
        ids = {pts[i].id for i in hit}
        t = self.doc.get("targets")
        new = Targets(groups=t.groups, points=[q for q in t.points if q.id not in ids])
        self._push(SetItem(self.doc, "targets", new, f"Delete points of {name}", merge))

    # --- path -------------------------------------------------------------------------------

    def _pattern_changed(self, text: str) -> None:
        name = self.current_group()
        if self._loading or self.doc is None or name is None:
            return
        t = self.doc.get("targets")
        groups = [g.model_copy(update={"pattern": text}) if g.name == name else g for g in t.groups]
        if groups != list(t.groups):
            self._push(
                SetItem(self.doc, "targets", Targets(groups=groups, points=t.points), f"Pattern of {name}")
            )
        else:
            self.update_path()

    def update_path(self) -> None:
        doc = self.doc
        if not self.show_path.isChecked() or doc is None or doc.project.part is None:
            self.path_view.clear()
            self.info.setText(getattr(self, "_info_text", ""))
            self.w.view.plotter.render()
            return
        t = doc.get("targets")
        runs, length, notes = [], 0.0, []
        for g in t.groups:
            pts = [p for p in t.points if p.group == g.name]
            if not pts:
                continue
            P = np.array([p.p for p in pts])
            N = np.array([p.n for p in pts])
            st = PatternSettings(g.pattern or "Zigzag", self.angle.value(), self.corner.currentText())
            try:
                o = order_points(P, N, st).order
            except ValueError as e:
                notes.append(f"{g.name}: {e}")
                continue
            run = P[o] + OFFSET_M * N[o]
            runs.append(run)
            if len(run) > 1:
                length += float(np.linalg.norm(np.diff(run, axis=0), axis=1).sum())
        scale = float(np.linalg.norm(doc.part_mesh().extents))
        self.path_view.show(runs, scale)
        text = f"Path: {length:.2f} m over {len(runs)} group(s)"
        self.info.setText("; ".join([getattr(self, "_info_text", ""), text, *notes]).strip("; "))
