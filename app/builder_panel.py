"""The Builder panel (design phase 9, section 8 *Package builder: merge*): make an end effector,
a rail, a gantry, a mobile robot or a part package from boxes, cylinders and meshes, preview it in
the 3D view (the project hidden while the Builder workspace is open), save the package folder and
use it in the project (one undo step). The editing logic is ``doc.builder.Builder``."""

from __future__ import annotations

import math
import shutil
import tempfile
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.meshes import to_pv
from app.undo import QtCommand
from core.schema import Pose
from core.transforms import pose_to_matrix
from core.urdf_package import STAGES, Frame, Part, safe
from doc.builder import LABELS, Builder
from doc.commands import SetItems

PREVIEW_COLOR = "#c8a060"
TCP_COLOR = "#e04040"
MESH_TYPES = "Meshes (*.stl *.obj *.ply *.step *.stp)"


def _spin(lo, hi, value, suffix, step=10.0, dec=0) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setSuffix(suffix)
    s.setValue(value)
    s.setKeyboardTracking(False)
    return s


def _row(*widgets) -> QHBoxLayout:
    r = QHBoxLayout()
    for w in widgets:
        r.addWidget(w)
    return r


class BuilderPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.w = window
        self.b = Builder()
        self.work = Path(tempfile.mkdtemp(prefix="rso_builder_"))  # imported meshes
        self.b.mesh_dir = self.work
        self.preview: list = []
        self._loading = False
        lay = QVBoxLayout(self)

        f = QFormLayout()
        self.kind = QComboBox()
        for k, label in LABELS.items():
            self.kind.addItem(label, k)
        self.kind.currentIndexChanged.connect(lambda _i: self.set_kind(self.kind.currentData()))
        f.addRow("Package", self.kind)
        self.name = QLineEdit(self.b.pkg.name)
        self.name.textChanged.connect(lambda s: self.b.rename(s or "package"))
        f.addRow("Name", self.name)
        lay.addLayout(f)

        g = QGroupBox("Parts")
        v = QVBoxLayout(g)
        self.parts = QListWidget()
        self.parts.setMaximumHeight(100)
        self.parts.currentRowChanged.connect(lambda _r: self._load_part())
        v.addWidget(self.parts)
        add = []
        for shape, label in (("box", "Add box"), ("cylinder", "Add cylinder")):
            bt = QPushButton(label)
            bt.clicked.connect(lambda _c=False, s=shape: self.add_shape(s))
            add.append(bt)
        bt = QPushButton("Add mesh...")
        bt.setToolTip("STL, OBJ, PLY or STEP (STEP files are meshed first).")
        bt.clicked.connect(lambda: self.add_mesh())
        add.append(bt)
        rm = QPushButton("Remove")
        rm.clicked.connect(self._remove)
        add.append(rm)
        v.addLayout(_row(*add))
        pf = QFormLayout()
        self.stage = QComboBox()
        self.stage.currentIndexChanged.connect(lambda _i: self._part_changed())
        pf.addRow("Moves with", self.stage)
        self.dims = [_spin(1, 100000, 100, " mm") for _ in range(3)]
        self.dims_label = QLabel("Size L / W / H")
        pf.addRow(self.dims_label, _row(*self.dims))
        self.pos = [_spin(-100000, 100000, 0, " mm") for _ in range(3)]
        pf.addRow("Position x / y / z", _row(*self.pos))
        self.rpy = [_spin(-360, 360, 0, " °", 5) for _ in range(3)]
        pf.addRow("Rotation r / p / y", _row(*self.rpy))
        for s in (*self.dims, *self.pos, *self.rpy):
            s.valueChanged.connect(lambda _v: self._part_changed())
        v.addLayout(pf)
        lay.addWidget(g)

        self.tcp_box = QGroupBox("TCPs (end effector)")
        tf = QFormLayout(self.tcp_box)
        self.tcps = QComboBox()
        self.tcps.currentIndexChanged.connect(lambda _i: self._load_tcp())
        bt = QPushButton("Add TCP")
        bt.clicked.connect(self._add_tcp)
        tf.addRow("TCP", _row(self.tcps, bt))
        self.tcp_pos = [_spin(-10000, 10000, 0, " mm") for _ in range(3)]
        tf.addRow("Position x / y / z", _row(*self.tcp_pos))
        self.tcp_rpy = [_spin(-360, 360, 0, " °", 5) for _ in range(3)]
        tf.addRow("Rotation r / p / y", _row(*self.tcp_rpy))
        for s in (*self.tcp_pos, *self.tcp_rpy):
            s.valueChanged.connect(lambda _v: self._tcp_changed())
        self.datums = QComboBox()
        self.datums.setToolTip("Coordinate systems of the STEP parts: a TCP placed exactly on one.")
        bt = QPushButton("Add TCP here")
        bt.clicked.connect(lambda: self.tcp_from_datum(self.datums.currentText()))
        self.datum_row = QWidget()
        self.datum_row.setLayout(_row(self.datums, bt))
        tf.addRow("From coordinate system", self.datum_row)
        self.contacts = QListWidget()
        self.contacts.setMaximumHeight(90)
        self.contacts.setToolTip(
            "Parts of this TCP that touch the work (sanding pad, probe tip): the collision check "
            "lets them touch the part."
        )
        self.contacts.itemChanged.connect(self._contact_changed)
        window.advanced_only(self.contacts)
        tf.addRow("Contact parts", self.contacts)
        lay.addWidget(self.tcp_box)

        self.coll_box = QGroupBox("Collision geometry")
        cf = QFormLayout(self.coll_box)
        from core.collision_mesh import MODE_LABELS

        self.coll_mode = QComboBox()
        for k, label in MODE_LABELS.items():
            self.coll_mode.addItem(label, k)
        self.coll_mode.currentIndexChanged.connect(lambda _i: self._collision_changed())
        cf.addRow("Mode", self.coll_mode)
        self.show_collision = QCheckBox("Show collision shapes")
        self.show_collision.toggled.connect(lambda _on: self.draw())
        cf.addRow(self.show_collision)
        bt = QPushButton("Check")
        bt.setToolTip("Check the package: names, stages, travel, meshes and their collision copies.")
        bt.clicked.connect(lambda: self.run_check())
        cf.addRow(bt)
        window.advanced_only(self.coll_box)
        lay.addWidget(self.coll_box)

        self.travel_box = QGroupBox("Travel")
        tr = QFormLayout(self.travel_box)
        self.tx = [_spin(-100000, 100000, v, " mm", 100) for v in (-1500, 1500)]
        self.ty = [_spin(-100000, 100000, v, " mm", 100) for v in (-1000, 1000)]
        self.tl = [_spin(0, 100000, 0, " mm", 50) for _ in range(2)]
        self.tx_label, self.ty_label = QLabel("X"), QLabel("Y")
        tr.addRow(self.tx_label, _row(*self.tx))
        tr.addRow(self.ty_label, _row(*self.ty))
        tr.addRow("Lift (0 / 0: none)", _row(*self.tl))
        for s in (*self.tx, *self.ty, *self.tl):
            s.valueChanged.connect(lambda _v: self._travel_changed())
        lay.addWidget(self.travel_box)

        self.mobile_box = QGroupBox("Mobile robot")
        mf = QFormLayout(self.mobile_box)
        bt = QPushButton("Add mobile base")
        bt.setToolTip("A chassis box on the floor (resize it after).")
        bt.clicked.connect(self.add_mobile_base)
        mf.addRow(bt)
        self.mast = _spin(100, 5000, 1200, " mm", 50)
        self.stroke = _spin(10, 5000, 800, " mm", 50)
        mf.addRow("Mast height", self.mast)
        mf.addRow("Stage travel", self.stroke)
        bt = QPushButton("Add vertical stage")
        bt.setToolTip("Mast + lifting plate; the robot mount goes on the plate.")
        bt.clicked.connect(lambda: self.add_vertical_stage())
        mf.addRow(bt)
        lay.addWidget(self.mobile_box)

        row = QHBoxLayout()
        bt = QPushButton("Open package...")
        bt.setToolTip("Load a saved package folder to change it.")
        bt.clicked.connect(lambda: self.open_package())
        row.addWidget(bt)
        bt = QPushButton("Save package...")
        bt.setToolTip("Write the package folder: URDF, package.yaml, meshes.")
        bt.clicked.connect(lambda: self.save())
        row.addWidget(bt)
        bt = QPushButton("Use in project")
        bt.setToolTip("Save the package in the project and make it the tool or the external axis.")
        bt.clicked.connect(lambda: self.use())
        row.addWidget(bt)
        lay.addLayout(row)
        self.status = QLabel()
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        lay.addStretch(1)
        self._load()

    @property
    def doc(self):
        return self.w.doc

    # --- model -> widgets ----------------------------------------------------------------------

    def _load(self) -> None:
        self._loading = True
        try:
            pkg = self.b.pkg
            self.kind.setCurrentIndex(self.kind.findData(pkg.kind))
            row = self.parts.currentRow()
            self.parts.clear()
            self.parts.addItems([f"{p.name} ({p.shape})" for p in pkg.parts])
            self.parts.setCurrentRow(min(max(row, 0), len(pkg.parts) - 1) if pkg.parts else -1)
            self.stage.clear()
            self.stage.addItems(list(STAGES[pkg.kind]))
            k = self.tcps.currentIndex()
            self.tcps.clear()
            self.tcps.addItems([t.name for t in pkg.tcps])
            self.tcps.setCurrentIndex(min(max(k, 0), len(pkg.tcps) - 1) if pkg.tcps else -1)
            self.tcp_box.setVisible(pkg.kind == "tool")
            self.travel_box.setVisible(pkg.kind not in ("tool", "part"))
            for w in (*self.tx, self.tx_label):
                w.setVisible(pkg.kind in ("rail", "gantry"))
            for w in (*self.ty, self.ty_label):
                w.setVisible(pkg.kind == "gantry")
            for s, v in zip(self.tx, pkg.x or (-1.5, 1.5), strict=True):
                s.setValue(v * 1000)
            for s, v in zip(self.ty, pkg.y or (-1.0, 1.0), strict=True):
                s.setValue(v * 1000)
            for s, v in zip(self.tl, pkg.lift or (0.0, 0.0), strict=True):
                s.setValue(v * 1000)
            self.mobile_box.setVisible(pkg.kind == "mobile")
            self.name.setText(pkg.name)
            self.coll_mode.setCurrentIndex(max(self.coll_mode.findData(pkg.collision.mode), 0))
            self.datums.clear()
            self.datums.addItems(self.b.datum_names())
            self.datum_row.setEnabled(self.datums.count() > 0)
        finally:
            self._loading = False
        self._load_part()
        self._load_tcp()
        self.draw()

    def _load_part(self) -> None:
        i = self.parts.currentRow()
        parts = self.b.pkg.parts
        on = 0 <= i < len(parts)
        for s in (self.stage, *self.dims, *self.pos, *self.rpy):
            s.setEnabled(on)
        if not on:
            return
        p = parts[i]
        self._loading = True
        try:
            self.stage.setCurrentText(p.stage)
            if p.shape == "box":
                vals, label = [v * 1000 for v in p.size], "Size L / W / H"
            elif p.shape == "cylinder":
                vals, label = [p.radius * 1000, p.height * 1000, 0], "Radius / height"
            else:
                vals, label = [0, 0, 0], "Mesh (file size)"
            self.dims_label.setText(label)
            for k, (s, v) in enumerate(zip(self.dims, vals, strict=True)):
                s.setValue(v)
                s.setVisible(p.shape == "box" or (p.shape == "cylinder" and k < 2))
            for s, v in zip(self.pos, p.pose.xyz, strict=True):
                s.setValue(v * 1000)
            for s, v in zip(self.rpy, p.pose.rpy, strict=True):
                s.setValue(math.degrees(v))
        finally:
            self._loading = False

    def _load_tcp(self) -> None:
        i = self.tcps.currentIndex()
        tcps = self.b.pkg.tcps
        if not 0 <= i < len(tcps):
            return
        self._loading = True
        try:
            self.contacts.clear()
            for p in self.b.pkg.parts:
                it = QListWidgetItem(p.name)
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                on = p.name in tcps[i].contact_parts
                it.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
                self.contacts.addItem(it)
            for s, v in zip(self.tcp_pos, tcps[i].pose.xyz, strict=True):
                s.setValue(v * 1000)
            for s, v in zip(self.tcp_rpy, tcps[i].pose.rpy, strict=True):
                s.setValue(math.degrees(v))
        finally:
            self._loading = False

    # --- widgets -> model ----------------------------------------------------------------------

    def _part_changed(self) -> None:
        if self._loading:
            return
        i = self.parts.currentRow()
        if not 0 <= i < len(self.b.pkg.parts):
            return
        p = self.b.pkg.parts[i]
        d = [s.value() / 1000 for s in self.dims]
        upd = {
            "stage": self.stage.currentText() or p.stage,
            "pose": Pose(
                xyz=tuple(s.value() / 1000 for s in self.pos),
                rpy=tuple(math.radians(s.value()) for s in self.rpy),
            ),
        }
        if p.shape == "box":
            upd["size"] = tuple(d)
        elif p.shape == "cylinder":
            upd["radius"], upd["height"] = d[0], d[1]
        self.b.set_part(i, p.model_copy(update=upd))
        self.draw()

    def _tcp_changed(self) -> None:
        if self._loading:
            return
        i = self.tcps.currentIndex()
        tcps = list(self.b.pkg.tcps)
        if not 0 <= i < len(tcps):
            return
        pose = Pose(
            xyz=tuple(s.value() / 1000 for s in self.tcp_pos),
            rpy=tuple(math.radians(s.value()) for s in self.tcp_rpy),
        )
        tcps[i] = tcps[i].model_copy(update={"pose": pose})
        self.b.set_tcps(tcps)
        self.draw()

    def _contact_changed(self, _item=None) -> None:
        if self._loading:
            return
        i = self.tcps.currentIndex()
        if not 0 <= i < len(self.b.pkg.tcps):
            return
        on = [
            self.contacts.item(k).text()
            for k in range(self.contacts.count())
            if self.contacts.item(k).checkState() == Qt.CheckState.Checked
        ]
        self.b.set_contacts(i, on)

    def set_contact(self, part: str, on: bool) -> None:
        for k in range(self.contacts.count()):
            it = self.contacts.item(k)
            if it.text() == part:
                it.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def tcp_from_datum(self, label: str) -> bool:
        try:
            f = self.b.tcp_from_datum(label)
        except ValueError as e:
            self.w.say(str(e))
            return False
        self._load()
        self.tcps.setCurrentIndex(self.tcps.findText(f.name))
        return True

    def _collision_changed(self) -> None:
        if self._loading:
            return
        c = self.b.pkg.collision.model_copy(update={"mode": self.coll_mode.currentData()})
        self.b._update(collision=c)
        self.draw()

    def collision_actors(self) -> list:
        return list(getattr(self, "_coll", []))

    def run_check(self) -> str:
        """The package's problems (or OK) in the status line; also builds every collision copy."""
        from core.urdf_package import part_collision

        problems = list(self.b.check())
        for p in self.b.pkg.parts:
            try:
                part_collision(self.b.pkg, p, self.b.mesh_dir or self.work)
            except Exception as e:  # noqa: BLE001 - shown to the user
                problems.append(f"{p.name}: collision shape: {e}")
        text = "Check: OK." if not problems else f"Check: {len(problems)} problem(s): " + "; ".join(problems)
        self.status.setText(text)
        self.w.say(text)
        return text

    def open_package(self, folder: Path | None = None) -> bool:
        if folder is None:
            d = QFileDialog.getExistingDirectory(self, "Package folder to open")
            if not d:
                return False
            folder = Path(d)
        try:
            urdf = self.b.open(Path(folder), self.work)
        except (ValueError, OSError) as e:
            self.w.say(f"Not opened: {e}")
            return False
        self._load()
        self.status.setText(f"Opened {urdf}")
        self.w.say(f"Package opened: {self.b.pkg.name} ({len(self.b.pkg.parts)} parts).")
        return True

    def _travel_changed(self) -> None:
        if self._loading:
            return
        k = self.b.pkg.kind
        self.b.set_travel(
            x=[s.value() / 1000 for s in self.tx] if k in ("rail", "gantry") else None,
            y=[s.value() / 1000 for s in self.ty] if k == "gantry" else None,
            lift=[s.value() / 1000 for s in self.tl],
        )

    # --- steps (also the test interface) -------------------------------------------------------

    def set_kind(self, kind: str) -> None:
        if self._loading or kind == self.b.pkg.kind:
            return
        self.b.set_kind(kind)
        if self.name.text() in ("", "my_tool", "my_part", "my_rail", "my_gantry", "my_mobile"):
            self.name.setText(f"my_{kind}")
        self._load()

    def add_shape(self, shape: str) -> Part:
        size = {"size": (0.2, 0.2, 0.2)} if shape == "box" else {"radius": 0.05, "height": 0.2}
        part = self.b.add(Part(name=shape, stage=self.b.default_stage(), shape=shape, **size))
        self._load()
        self.parts.setCurrentRow(len(self.b.pkg.parts) - 1)
        return part

    def add_mesh(self, path: Path | None = None) -> Part | None:
        if path is None:
            f, _ = QFileDialog.getOpenFileName(self, "Add a mesh", "", MESH_TYPES)
            if not f:
                return None
            path = Path(f)
        path = Path(path)
        name = safe(path.stem)
        datums = []
        try:
            if path.suffix.lower() in (".step", ".stp"):
                from core.step_datums import read_datums
                from core.tool_import import step_mesh

                rel = f"{name}.stl"
                step_mesh(path).export(self.work / rel)
                units = "m"
                datums = read_datums(path.read_bytes().decode("latin-1", errors="replace"))
            else:
                rel = f"{name}{path.suffix.lower()}"
                shutil.copy(path, self.work / rel)
                units = "mm"
        except Exception as e:  # noqa: BLE001 - any mesh reader error is shown, the package unchanged
            self.w.say(f"Mesh not added: {e}")
            return None
        part = self.b.add(Part(name=name, stage=self.b.default_stage(), shape="mesh", mesh=rel, units=units))
        if datums:
            from core.transforms import matrix_to_pose

            self.b.set_datums(len(self.b.pkg.parts) - 1, {d.name: matrix_to_pose(d.T) for d in datums})
            self.w.say(f"{path.name}: {len(datums)} coordinate system(s); add a TCP on one in the TCP box.")
        self._load()
        self.parts.setCurrentRow(len(self.b.pkg.parts) - 1)
        return part

    def _remove(self) -> None:
        i = self.parts.currentRow()
        if 0 <= i < len(self.b.pkg.parts):
            self.b.remove(i)
            self._load()

    def _add_tcp(self) -> None:
        names = {t.name for t in self.b.pkg.tcps}
        k = 2
        while f"tcp_{k}" in names:
            k += 1
        self.b.set_tcps([*self.b.pkg.tcps, Frame(name=f"tcp_{k}" if names else "tcp")])
        self._load()
        self.tcps.setCurrentIndex(len(self.b.pkg.tcps) - 1)

    def set_dims(self, i: int, mm) -> None:
        self.parts.setCurrentRow(i)
        for s, v in zip(self.dims, mm, strict=False):
            s.setValue(v)

    def set_stage(self, i: int, stage: str) -> None:
        self.parts.setCurrentRow(i)
        self.stage.setCurrentText(stage)

    def set_position(self, i: int, mm) -> None:
        self.parts.setCurrentRow(i)
        for s, v in zip(self.pos, mm, strict=True):
            s.setValue(v)

    def set_tcp_position(self, i: int, mm) -> None:
        self.tcps.setCurrentIndex(i)
        for s, v in zip(self.tcp_pos, mm, strict=True):
            s.setValue(v)

    def set_travel_mm(self, x=None, y=None, lift=None) -> None:
        for spins, v in ((self.tx, x), (self.ty, y), (self.tl, lift)):
            if v is not None:
                for s, val in zip(spins, v, strict=True):
                    s.setValue(val)
        self._travel_changed()

    def add_mobile_base(self) -> None:
        if self.b.pkg.kind != "mobile":
            self.set_kind("mobile")
        self.b.add_mobile_base()
        self._load()

    def add_vertical_stage(self, mast_mm: float | None = None, travel_mm: float | None = None) -> bool:
        try:
            self.b.add_vertical_stage(
                (mast_mm or self.mast.value()) / 1000, (travel_mm or self.stroke.value()) / 1000
            )
        except ValueError as e:
            self.w.say(f"No vertical stage: {e}")
            return False
        self._load()
        return True

    # --- preview -------------------------------------------------------------------------------

    def _clear_preview(self) -> None:
        pl = self.w.view.plotter
        for a in self.preview:
            pl.remove_actor(a, render=False)
        self.preview = []

    def draw(self) -> None:
        from core.carrier import primitive_mesh
        from core.schema_base import Primitive

        self._clear_preview()
        pl = self.w.view.plotter
        visual: dict = {}  # part name -> its drawn mesh (what it collides as, when no copy is made)
        on = self.w.view.isolated
        for p in self.b.pkg.parts:
            try:
                prim = Primitive(
                    name=p.name,
                    shape=p.shape,
                    size=p.size,
                    radius=p.radius,
                    height=p.height,
                    mesh=str(self.work / p.mesh) if p.shape == "mesh" else None,
                    units=p.units,
                )
                m = primitive_mesh(prim)
            except Exception:  # noqa: BLE001 - a part that cannot be drawn is skipped in the preview
                continue
            visual[p.name] = m
            a = pl.add_mesh(
                to_pv(m), color=PREVIEW_COLOR, reset_camera=False, render=False, smooth_shading=True
            )
            a.user_matrix = pose_to_matrix(p.pose)
            a.SetVisibility(on)
            self.preview.append(a)
        if self.b.pkg.kind == "tool":
            import pyvista as pv

            for t in self.b.pkg.tcps:
                T = pose_to_matrix(t.pose)
                a = pl.add_mesh(pv.Sphere(radius=0.008), color=TCP_COLOR, reset_camera=False, render=False)
                a.user_matrix = T
                a.SetVisibility(on)
                self.preview.append(a)
                arrow = pv.Arrow(start=(0, 0, 0), direction=(0, 0, 1), scale=0.06)
                a = pl.add_mesh(arrow, color=TCP_COLOR, reset_camera=False, render=False)
                a.user_matrix = T
                a.SetVisibility(on)
                self.preview.append(a)
        self._coll = []
        if self.show_collision.isChecked():
            from core.urdf_package import part_collision

            for p in self.b.pkg.parts:
                try:
                    m = part_collision(self.b.pkg, p, self.b.mesh_dir or self.work)
                except Exception:  # noqa: BLE001 - Check reports it
                    continue
                m = m if m is not None else visual.get(p.name)
                if m is None:
                    continue
                a = pl.add_mesh(
                    to_pv(m),
                    color="#3a8ee6",
                    opacity=0.35,
                    style="wireframe",
                    reset_camera=False,
                    render=False,
                )
                a.user_matrix = pose_to_matrix(p.pose)
                a.SetVisibility(on)
                self.preview.append(a)
                self._coll.append(a)
        pl.render()

    def show(self, on: bool) -> None:
        """The Builder workspace opened / closed: only the package is shown while it is open."""
        self.w.view.set_isolated(on)
        for a in self.preview:
            a.SetVisibility(on)
        if on and self.preview:
            b = np.array([a.GetBounds() for a in self.preview])
            lo, hi = b[:, 0::2].min(axis=0), b[:, 1::2].max(axis=0)
            self.w.view.plotter.reset_camera(bounds=(lo[0], hi[0], lo[1], hi[1], lo[2], hi[2]))
        self.w.view.plotter.render()

    # --- output --------------------------------------------------------------------------------

    def save(self, dest: Path | None = None) -> Path | None:
        problems = self.b.check()
        if problems:
            self.w.say("Not saved: " + "; ".join(problems))
            return None
        if dest is None:
            d = QFileDialog.getExistingDirectory(self, "Folder to save the package in")
            if not d:
                return None
            dest = Path(d) / safe(self.b.pkg.name)
        try:
            urdf = self.b.write(Path(dest))
        except (ValueError, OSError) as e:
            self.w.say(f"Not saved: {e}")
            return None
        self.status.setText(f"Saved {urdf}")
        self.w.say(f"Package saved: {urdf.parent}")
        return urdf

    def use(self, dest: Path | None = None) -> bool:
        """The package becomes the project's tool or external axis (one undo step); it is written to
        ``<project>/assets/packages/<name>`` (an unsaved project or an example: asks for a folder)."""
        if self.b.pkg.kind == "part":
            self.w.say("A part package is used with File > Import part (save it first).")
            return False
        problems = self.b.check()
        if problems:
            self.w.say("Not used: " + "; ".join(problems))
            return False
        if dest is None:
            doc = self.doc
            if doc.folder is not None and not self.w.is_example:
                dest = doc.folder / "assets" / "packages" / safe(self.b.pkg.name)
            else:
                d = QFileDialog.getExistingDirectory(self, "Folder to save the package in")
                if not d:
                    return False
                dest = Path(d) / safe(self.b.pkg.name)
        try:
            values = self.b.use(self.doc, Path(dest))
            self.doc.validate(values)
        except (ValueError, OSError) as e:
            self.w.say(f"Not used: {e}")
            return False
        what = "tool" if "tool" in values else "external axis"
        self.w.undo_stack.push(
            QtCommand(SetItems(self.doc, values, f"Builder: {self.b.pkg.name} as the {what}"))
        )
        self.status.setText(f"{self.b.pkg.name} is the project's {what}.")
        self.w.say(f"{self.b.pkg.name} is now the project's {what}.")
        return True
