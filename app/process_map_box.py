"""Process map controls in the Paths panel (review round 2026-12-02): paint the part as the tool's
footprint passes during playback (doc.process_map), by pass count or dwell time, the full heat map
at the end of the cycle; the footprint drawn on the tool; *Footprint...* edits it (the sander's
disc, the scanner's field of view, the spray plume table). Visual only."""

from __future__ import annotations

import numpy as np
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.undo import QtCommand
from doc.commands import SetItem

SHAPES = (
    ("From the tool's process", "auto"),
    ("Disc (sander, grinder)", "disc"),
    ("Field of view (scanner)", "fov"),
    ("Spray plume", "plume"),
)


def footprint_mesh(fp, process: str):
    """The footprint in the TCP frame (z into the part) as a pyvista mesh, for the tool."""
    import pyvista as pv

    shape = fp.resolved(process)
    if shape == "fov":
        w, d = fp.fov_w_m, fp.fov_d_m
        h = max(w, d)
        rect = pv.Plane(center=(0, 0, 0), direction=(0, 0, 1), i_size=w, j_size=d)
        apex = np.array([0.0, 0.0, -h])
        corners = [(sx * w / 2, sy * d / 2, 0.0) for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1))]
        lines = [pv.Line(apex, c) for c in corners]
        return pv.merge([rect, *lines])
    if shape == "plume":
        s, w = fp.plume_standoff_m, fp.width_m()
        return pv.Cone(center=(0, 0, -s / 2), direction=(0, 0, -1), height=s, radius=w / 2, resolution=32)
    r = fp.disc_d_m / 2
    return pv.Disc(center=(0, 0, 0), inner=0.0, outer=r, normal=(0, 0, 1), c_res=48)


class ProcessMapBox(QGroupBox):
    def __init__(self, window, panel):
        super().__init__("Process map")
        self.w, self.panel = window, panel
        self.setToolTip(__doc__)
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.on = QCheckBox("Paint the part")
        self.on.setToolTip("Paint the part as the tool passes during playback; at the end, the heat map.")
        self.kind = QComboBox()
        self.kind.addItem("Passes", "passes")
        self.kind.addItem("Dwell time", "dwell")
        row.addWidget(self.on)
        row.addWidget(self.kind)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.show_fp = QCheckBox("Footprint on the tool")
        self.edit_btn = QPushButton("Footprint...")
        row.addWidget(self.show_fp)
        row.addWidget(self.edit_btn)
        lay.addLayout(row)
        self.on.toggled.connect(lambda _on: self.refresh())
        self.kind.currentIndexChanged.connect(lambda _i: self.refresh())
        self.show_fp.toggled.connect(lambda _on: self.draw_footprint())
        self.edit_btn.clicked.connect(lambda: FootprintDialog(self.w).exec())
        self.pm = None
        self._key = None
        self._top: dict[str, float] = {}

    # --- the map -------------------------------------------------------------------------------

    def _map(self):
        p = self.panel
        doc, out = p.out_doc, p.out
        if out is None or doc is None or doc.project.part is None:
            return None
        fp = doc.get("footprint")
        key = (id(out), fp, doc.get("tool").process)
        if key != self._key:
            from doc.process_map import ProcessMap, fine_mesh

            proc = doc.get("tool").process
            self.pm = ProcessMap(fine_mesh(doc, fp, proc), out.plan.samples, out.times, fp, proc)
            passes, dwell = self.pm.upto(len(out.plan.samples) - 1)  # the colour scale of the end
            self._top = {
                "passes": min(4.0, max(1.0, float(passes.max()))),
                "dwell": max(float(dwell.max()), 1e-9),
            }
            self._key = key
        return self.pm

    def reset(self) -> None:
        """New or no paths: the map is made again when needed."""
        self.pm = self._key = None
        self.refresh()
        self.draw_footprint()

    def refresh(self) -> None:
        """Paint up to the sample shown (or put back what the Plan panel shows)."""
        self.kind.setEnabled(self.on.isChecked())
        self._legend_kind = None
        if not self.on.isChecked() or self.panel.out is None:
            if hasattr(self.w, "update_legend"):
                self.w.update_legend()
            self.w.plan._overlays()  # coverage or the plain part
            return
        self.update_to(self.panel.slider.value())

    def update_to(self, i: int) -> None:
        if not self.on.isChecked():
            return
        if (
            hasattr(self.w, "update_legend")
            and getattr(self, "_legend_kind", None) != self.kind.currentData()
        ):
            self._legend_kind = self.kind.currentData()
            self.w.update_legend()
        pm = self._map()
        if pm is None:
            return
        kind = self.kind.currentData()
        passes, dwell = pm.upto(int(i))
        vals = passes if kind == "passes" else dwell
        self.w.view.paint_part(pm.mesh, pm.colors(vals, kind, self._top.get(kind)))

    def legend(self) -> list[tuple[str, str]]:
        """(colour, text) of the heat map shown, for the view's colour key."""
        from doc.process_map import ProcessMap

        kind = self.kind.currentData()
        top = self._top.get(kind) or (4.0 if kind == "passes" else 1.0)
        if kind == "passes":
            vals = [0.0, *range(1, int(top) + 1)]
            texts = ["Not passed"] + [f"{v} pass{'es' if v > 1 else ''}" for v in vals[1:]]
            if int(top) >= 4:
                texts[-1] = f"{int(top)}+ passes"
        else:
            vals = [0.0, top / 4, top / 2, 3 * top / 4, top]
            texts = ["No dwell"] + [f"{v:.2f} s" for v in vals[1:]]
        rgb = ProcessMap.colors(np.array(vals, float), kind, top)
        return [
            ("#" + "".join(f"{int(c):02x}" for c in col), txt) for col, txt in zip(rgb, texts, strict=True)
        ]

    def draw_footprint(self) -> None:
        doc = self.w.doc
        on = self.show_fp.isChecked() and doc is not None and doc.get("tool") is not None
        self.w.view.set_footprint(
            footprint_mesh(doc.get("footprint"), doc.get("tool").process) if on else None
        )

    def document_changed(self, item: str) -> None:
        if item in ("footprint", "tool"):
            self._key = None
            self.draw_footprint()
            if self.on.isChecked():
                self.refresh()


class FootprintDialog(QDialog):
    """Edit the footprint (one undo step on OK)."""

    def __init__(self, window):
        super().__init__(window)
        self.w = window
        self.setWindowTitle("Tool footprint")
        fp = window.doc.get("footprint")
        f = QFormLayout(self)
        self.shape = QComboBox()
        for text, key in SHAPES:
            self.shape.addItem(text, key)
        self.shape.setCurrentIndex([k for _, k in SHAPES].index(fp.shape))
        f.addRow("Shape", self.shape)

        def mm(v, top=5000.0):
            s = QDoubleSpinBox()
            s.setRange(1.0, top)
            s.setDecimals(0)
            s.setSuffix(" mm")
            s.setValue(v * 1000)
            return s

        self.disc = mm(fp.disc_d_m, 2000.0)
        self.fov_w, self.fov_d = mm(fp.fov_w_m), mm(fp.fov_d_m)
        self.standoff = mm(fp.plume_standoff_m, 2000.0)
        f.addRow("Disc diameter", self.disc)
        f.addRow("Field of view width (tool x)", self.fov_w)
        f.addRow("Field of view depth (tool y)", self.fov_d)
        f.addRow("Spray gun stand-off", self.standoff)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Stand-off (mm)", "Spray width (mm)"])
        for s, w in fp.plume:
            self._add_row(s * 1000, w * 1000)
        f.addRow("Spray plume", self.table)
        row = QHBoxLayout()
        add, rm = QPushButton("Add row"), QPushButton("Remove row")
        add.clicked.connect(lambda: self._add_row(300.0, 200.0))
        rm.clicked.connect(lambda: self.table.removeRow(max(0, self.table.currentRow())))
        row.addWidget(add)
        row.addWidget(rm)
        f.addRow(row)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _add_row(self, s_mm: float, w_mm: float) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(f"{s_mm:g}"))
        self.table.setItem(r, 1, QTableWidgetItem(f"{w_mm:g}"))

    def value(self):
        """The edited footprint; ValueError when the plume table is not numbers > 0."""
        rows = []
        for r in range(self.table.rowCount()):
            a, b = self.table.item(r, 0), self.table.item(r, 1)
            if a is None or b is None or not a.text().strip():
                continue
            rows.append((float(a.text()) / 1000, float(b.text()) / 1000))
        cur = self.w.doc.get("footprint")
        return type(cur).model_validate(
            {
                **cur.model_dump(),
                "shape": self.shape.currentData(),
                "disc_d_m": self.disc.value() / 1000,
                "fov_w_m": self.fov_w.value() / 1000,
                "fov_d_m": self.fov_d.value() / 1000,
                "plume_standoff_m": self.standoff.value() / 1000,
                "plume": rows or cur.plume,
            }
        )

    def accept(self) -> None:
        try:
            new = self.value()
        except ValueError as e:
            self.w.say(f"Footprint not changed: {e}")
            return
        doc = self.w.doc
        if new != doc.get("footprint"):
            self.w.undo_stack.push(QtCommand(SetItem(doc, "footprint", new, "Tool footprint")))
        super().accept()
