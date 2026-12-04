"""View > Graphics > Settings (design 6.4): a preset and the switches behind it, like CAD programs.
Changes show in the 3D view at once; OK keeps them (saved per user), Cancel puts back what was
there. *Measure frame rate* redraws the scene a few times to help pick the settings."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from app.graphics import PRESETS, save_settings

CUSTOM = "Custom"
AA = {"none": "Off", "fxaa": "FXAA (fast)", "msaa": "MSAA (smooth, slower)"}
SWITCHES = {
    "ssao": ("Ambient occlusion", "Darker creases and corners: reads shapes better, costs GPU time."),
    "shadows": ("Shadows", "Shadows from the scene light; slow on large parts; no feature edges then."),
    "edges": ("Feature edges", "CAD-style lines on part creases and borders."),
    "transparency": ("Transparency quality", "Correct overlap of see-through items (depth peeling); slower."),
    "simple_cube": (
        "Simple view cube",
        "No highlight under the mouse on the view cube (clicks and drags still work): for graphics "
        "cards that draw the cube wrongly.",
    ),
    "lod_while_moving": (
        "Simplified display while moving",
        "Large parts are drawn with fewer triangles while the view turns; full detail when it stops.",
    ),
}


class GraphicsDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.w = window
        self.setWindowTitle("Graphics settings")
        self._old = window.view.graphics
        self._loading = False
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.preset = QComboBox()
        self.preset.addItems([*PRESETS, CUSTOM])
        self.preset.setToolTip("Performance suits older graphics cards; Quality looks best.")
        self.preset.currentTextChanged.connect(self._preset)
        f.addRow("Preset", self.preset)
        self.aa = QComboBox()
        for k, label in AA.items():
            self.aa.addItem(label, k)
        self.aa.setToolTip("Smooths jagged edges.")
        self.aa.currentIndexChanged.connect(lambda _i: self._changed())
        f.addRow("Anti-aliasing", self.aa)
        self.switches: dict[str, QCheckBox] = {}
        for key, (label, tip) in SWITCHES.items():
            c = QCheckBox(label)
            c.setToolTip(tip)
            c.toggled.connect(lambda _on: self._changed())
            self.switches[key] = c
            f.addRow(c)
        from PySide6.QtWidgets import QSpinBox

        self._old_scale = window.view.target_scale
        self.target_size = QSpinBox()
        self.target_size.setRange(25, 1000)
        self.target_size.setSingleStep(25)
        self.target_size.setSuffix(" %")
        self.target_size.setValue(round(self._old_scale * 100))
        self.target_size.setToolTip("Size of the target markers on the part (100 % follows the part's size).")
        self.target_size.valueChanged.connect(lambda v: self.w.view.set_target_scale(v / 100))
        f.addRow("Target size", self.target_size)
        lay.addLayout(f)
        row = QHBoxLayout()
        b = QPushButton("Measure frame rate")
        b.setToolTip("Redraws the current scene a few times; above about 20 frames per second feels smooth.")
        b.clicked.connect(self.measure)
        self.fps = QLabel("")
        row.addWidget(b)
        row.addWidget(self.fps, 1)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        name = next((n for n, g in PRESETS.items() if g == self._old), CUSTOM)
        self._show(self._old, name)

    def _show(self, gs, name: str) -> None:
        self._loading = True
        try:
            self.preset.setCurrentText(name)
            self.aa.setCurrentIndex(self.aa.findData(gs.aa))
            for k, c in self.switches.items():
                c.setChecked(bool(getattr(gs, k)))
        finally:
            self._loading = False

    def settings(self):
        return replace(
            self._old, aa=self.aa.currentData(), **{k: c.isChecked() for k, c in self.switches.items()}
        )

    def _preset(self, name: str) -> None:
        if self._loading or name not in PRESETS:
            return
        self._show(PRESETS[name], name)
        self.w.view.apply_graphics(PRESETS[name])

    def _changed(self) -> None:
        self.switches["edges"].setEnabled(not self.switches["shadows"].isChecked())
        if self._loading:
            return
        gs = self.settings()
        name = next((n for n, g in PRESETS.items() if g == gs), CUSTOM)
        self._loading = True
        self.preset.setCurrentText(name)
        self._loading = False
        self.w.view.apply_graphics(gs)

    def measure(self) -> float:
        fps = self.w.view.measure_fps()
        self.fps.setText(f"{fps:.0f} frames per second")
        return fps

    def accept(self) -> None:
        gs = self.settings()
        name = self.preset.currentText()
        self.w.view.apply_graphics(gs)
        save_settings(name, gs)
        from app.graphics import save_target_scale

        save_target_scale(self.target_size.value() / 100)
        self.w._mark_preset(name)
        super().accept()

    def reject(self) -> None:
        self.w.view.apply_graphics(self._old)
        if self.w.view.target_scale != self._old_scale:
            self.w.view.set_target_scale(self._old_scale)
        super().reject()
