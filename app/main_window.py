"""The main window (design 7.1): menus, the workspace bar, model tree | 3D view | properties, status.

One document at a time; the GUI thread is its only writer (design 6.3). Opening an example opens it
read-only: *Save* on it asks for a new folder, so the shipped examples are never changed (user note
in v1: "autosave should not change example files").
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QUndoStack
from PySide6.QtWidgets import (
    QDockWidget,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from app.builder_panel import BuilderPanel
from app.graphics import PRESETS, load_settings, save_settings
from app.jog_panel import JogPanel
from app.model_tree import ModelTree
from app.paths_panel import PathsPanel
from app.pick_tools import MODES, PickTools
from app.plan_panel import PlanPanel
from app.properties import PropertiesPanel
from app.quote_panel import QuotePanel
from app.real_cell_panel import RealCellPanel
from app.setup_panel import SetupPanel
from app.study_panel import StudyPanel
from app.targets_panel import TargetsPanel
from app.undo import QtCommand
from app.viewport import Viewport
from app.walkthrough import Walkthrough
from core.schema import Project
from doc.commands import SetItems
from doc.document import Document
from doc.files import ProjectError, import_part, open_project, save_project

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
APP_NAME = "Robot System Optimizer"


def examples() -> list[Path]:
    return (
        sorted(p for p in EXAMPLES.iterdir() if (p / "project.json").is_file()) if EXAMPLES.is_dir() else []
    )


def _scrolled(panel):
    """``panel`` in a frameless scroll area: a panel taller than its dock scrolls instead of being
    squeezed or cut off (Advanced mode, small screens)."""
    from PySide6.QtWidgets import QFrame, QScrollArea

    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(panel)
    return area


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.doc = None
        self.is_example = False
        self.undo_stack = QUndoStack(self)
        self.undo_stack.cleanChanged.connect(lambda clean: self.setWindowModified(not clean))
        self.resize(1500, 900)

        self.view = Viewport(self)
        self.tools = PickTools(self.view, self.add_point, self.delete_points, self.say)
        self.tree = ModelTree()
        self.props = PropertiesPanel(self.undo_stack)
        self.tree.item_selected.connect(self.props.show_item)
        self.tree.visibility_changed.connect(self._tree_visibility)
        from app.collision_menu import collision_actions

        center = QWidget()
        lay = QVBoxLayout(center)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.view, 1)
        self.setCentralWidget(center)
        self.hint = QLabel()  # before the panels: they report through say()
        self.targets = TargetsPanel(self)
        self.setup = SetupPanel(self)
        self.jog = JogPanel(self)
        self.plan = PlanPanel(self)
        self.quote = QuotePanel(self)
        self.paths = PathsPanel(self)
        self.real = RealCellPanel(self)
        self.builder = BuilderPanel(self)
        self.study = StudyPanel(self)
        from app.results_panel import ResultsPanel

        self.results = ResultsPanel(self)
        lay.addWidget(self.paths.playbar)  # path playback under the view
        self.tree.item_selected.connect(self._tree_selected)
        self.tree.properties_requested.connect(self.show_properties)
        from app.mover import Mover

        self.mover = Mover(self)  # the move handle of the part / zone selected in the tree
        self.view.on_context = self._view_context  # right-click in the view (user, 2026-12-03)
        self.tree.item_selected.connect(self.mover.attach)
        self.tree.selection_cleared.connect(lambda: self.mover.attach(None))
        self.tools.points_changed.append(self._points_changed)
        self.tree.overlays = self.plan.overlay_rows
        self.tree.paths_row = self._paths_row
        from app.view_menu import view_actions

        self.tree.extra_actions = lambda item_id: (
            view_actions(self, item_id)
            + collision_actions(self, item_id)
            + self.plan.tree_actions(item_id)
            + self._part_actions(item_id)
            + self._handle_actions(item_id)
        )
        self.tree.delete_requested.connect(lambda k: self.delete_part() if k == "part" else None)
        self.docks: dict[str, QDockWidget] = {}
        for title, w, area in (
            ("Model", self.tree, Qt.DockWidgetArea.LeftDockWidgetArea),
            ("Targets", self.targets, Qt.DockWidgetArea.RightDockWidgetArea),
            ("Setup", self.setup, Qt.DockWidgetArea.RightDockWidgetArea),
            ("Jog", self.jog, Qt.DockWidgetArea.RightDockWidgetArea),
            ("Plan", self.plan, Qt.DockWidgetArea.RightDockWidgetArea),
            ("Quote", self.quote, Qt.DockWidgetArea.RightDockWidgetArea),
            ("Paths", self.paths, Qt.DockWidgetArea.RightDockWidgetArea),
            ("Real cell", self.real, Qt.DockWidgetArea.RightDockWidgetArea),
            ("Builder", self.builder, Qt.DockWidgetArea.RightDockWidgetArea),
            ("Studies", self.study, Qt.DockWidgetArea.RightDockWidgetArea),
            ("Results", self.results, Qt.DockWidgetArea.RightDockWidgetArea),
        ):
            dock = QDockWidget(title, self)
            dock.setObjectName(title)
            dock.setWidget(w if title == "Model" else _scrolled(w))  # user: settings cut off
            dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable)
            self.addDockWidget(area, dock)
            self.docks[title] = dock
        from PySide6.QtWidgets import QTabWidget

        self.setTabPosition(Qt.DockWidgetArea.AllDockWidgetAreas, QTabWidget.TabPosition.North)
        self.tabifyDockWidget(self.docks["Targets"], self.docks["Setup"])
        self.tabifyDockWidget(self.docks["Setup"], self.docks["Jog"])
        self.tabifyDockWidget(self.docks["Jog"], self.docks["Plan"])
        self.tabifyDockWidget(self.docks["Plan"], self.docks["Quote"])
        self.tabifyDockWidget(self.docks["Quote"], self.docks["Paths"])
        self.tabifyDockWidget(self.docks["Paths"], self.docks["Results"])
        self.tabifyDockWidget(self.docks["Paths"], self.docks["Real cell"])
        self.tabifyDockWidget(self.docks["Real cell"], self.docks["Builder"])
        self.tabifyDockWidget(self.docks["Builder"], self.docks["Studies"])
        self.docks["Targets"].raise_()
        self.statusBar().addWidget(self.hint, 1)
        from PySide6.QtWidgets import QProgressBar

        self.busy_label = QLabel()
        self.busy_bar = QProgressBar()
        self.busy_bar.setFixedWidth(220)
        self.busy_bar.setTextVisible(False)
        self.statusBar().addPermanentWidget(self.busy_label)
        self.statusBar().addPermanentWidget(self.busy_bar)
        self.idle()
        from app.capture import Capture

        self.capture = Capture(self)
        self.statusBar().addPermanentWidget(self.capture.badge)
        self.walk = Walkthrough(self)
        self._menus()
        name, gs = load_settings()
        self.view.apply_graphics(gs)
        from app.graphics import load_target_scale

        self.view.target_scale = load_target_scale()
        self._mark_preset(name)
        from app.theme import saved_dark

        if saved_dark():
            self.dark_action.setChecked(True)
            self.set_dark(True, save=False)
        # the Builder shows only the package it makes while its panel is in front
        self.docks["Builder"].visibilityChanged.connect(self.builder.show)
        self._title()

    # --- menus and toolbars ---------------------------------------------------------------

    def _record(self, on: bool) -> None:
        if on:
            self.capture.start()
        else:
            self.capture.stop()
        self.record_action.setChecked(self.capture.recording)
        self.record_action.setText("Stop &recording" if self.capture.recording else "&Record video")

    def _act(self, menu, text, slot, shortcut=None, tip=""):
        a = QAction(text, self)
        a.triggered.connect(slot)
        if shortcut is not None:
            a.setShortcut(shortcut)
        if tip:
            a.setStatusTip(tip)
        menu.addAction(a)
        return a

    def _menus(self) -> None:
        mb = self.menuBar()
        f = mb.addMenu("&File")
        self._act(f, "&New project", self.new_document, QKeySequence.StandardKey.New)
        self._act(f, "&Open project...", self.open_dialog, QKeySequence.StandardKey.Open)
        self._act(f, "&Import part (STEP / STL)...", self.import_dialog, "Ctrl+I")
        ex = f.addMenu("Open &example")
        for p in examples():
            self._act(ex, p.name.replace("_", " "), lambda _=False, p=p: self.open_folder(p))
        f.addSeparator()
        self._act(f, "&Save", self.save, QKeySequence.StandardKey.Save)
        self._act(f, "Save &as...", self.save_as, QKeySequence.StandardKey.SaveAs)
        f.addSeparator()
        self._act(f, "&Quit", self.close, QKeySequence.StandardKey.Quit)
        e = mb.addMenu("&Edit")
        u = self.undo_stack.createUndoAction(self, "&Undo")
        u.setShortcut(QKeySequence.StandardKey.Undo)
        r = self.undo_stack.createRedoAction(self, "&Redo")
        r.setShortcut(QKeySequence.StandardKey.Redo)
        e.addActions([u, r])
        v = mb.addMenu("&View")
        self.view_actions = []
        for name, key in (("Fit", "F"), ("Iso", "0"), ("Top", "7"), ("Front", "1"), ("Right", "3")):
            n = name.lower()
            self.view_actions.append(self._act(v, name, lambda _=False, n=n: self.view.view(n), key))
        g = v.addMenu("&Graphics")
        self.preset_group = QActionGroup(self)
        for name in PRESETS:
            a = self._act(g, name, lambda _=False, n=name: self.set_preset(n))
            a.setCheckable(True)
            self.preset_group.addAction(a)
        g.addSeparator()
        self._act(g, "&Settings...", self.graphics_settings)
        self.snap_action = self._act(v, "&Snap moves (10 mm / 5°)", lambda _on: None)
        self.snap_action.setCheckable(True)
        self.snap_action.setChecked(True)
        self.world_frame_action = self._act(
            v, "&World coordinate frame", lambda on: self.set_frame("world", 0.5 if on else None)
        )
        self.world_frame_action.setCheckable(True)
        self.legend_action = self._act(v, "Colour &key", lambda on: self.view.legend.setVisible(on))
        self.legend_action.setCheckable(True)
        self.legend_action.setChecked(True)
        self.dark_action = self._act(v, "&Dark mode", self.set_dark, "Ctrl+Shift+D")
        self.dark_action.setCheckable(True)
        self.advanced_action = self._act(v, "&Advanced mode", self.set_advanced, "Ctrl+Shift+A")
        self.mode_action = self._act(
            v, "&Quick quote mode", lambda on: self.set_mode("quote" if on else "engineering")
        )
        self.mode_action.setCheckable(True)
        self.advanced_action.setCheckable(True)
        self.advanced_action.setChecked(self.advanced)
        self.advanced_action.setToolTip(
            "Show the expert settings (planner methods, tool shape, tolerances...)."
        )
        v.addSeparator()
        self._act(
            v,
            "&Screenshot",
            lambda: self.capture.screenshot(),
            "F12",
            "Save the view (or the window, see below) as a PNG and copy it to the clipboard.",
        )
        self.record_action = self._act(
            v, "&Record video", self._record, "Ctrl+F12", "Start / stop recording the view as an MP4."
        )
        self.record_action.setCheckable(True)
        a = self._act(v, "Capture the whole &window", lambda on: setattr(self.capture, "whole", on))
        a.setCheckable(True)
        a.setStatusTip(
            "Screenshots and recordings show the whole window, panels included, not just the view."
        )
        a = self._act(v, "Also save a &GIF", lambda on: setattr(self.capture, "gif", on))
        a.setCheckable(True)
        a.setStatusTip("When a recording stops, also write an animated GIF (10 frames a second).")
        hm = mb.addMenu("&Help")
        self.guide_action = self._act(hm, "&User guide", self.show_guide, "F1")
        self._act(hm, "&Start page", self.start_page)
        self.walk_action = self._act(hm, "First &quote walkthrough", lambda on: self.walk.set_on(on))
        self.walk_action.setCheckable(True)
        e.addSeparator()
        self._act(e, "Select the &whole part", lambda: self.tools.select_all(), "Ctrl+A")
        self.clear_action = self._act(e, "&Clear the selection", self.clear_selection, "Esc")
        self.delete_action = self._act(e, "&Delete selected targets", self.delete_key, "Del")
        self.mode_group = QActionGroup(self)
        self.mode_actions = {}
        for mode in MODES:
            a = QAction(mode, self)
            a.setCheckable(True)
            a.setStatusTip(f"Mouse tool: {mode}")
            a.triggered.connect(lambda _=False, m=mode: self.set_tool_mode(m))
            self.mode_group.addAction(a)
            self.mode_actions[mode] = a
        self.mode_actions["Orbit"].setChecked(True)
        self.targets.add_tool_buttons(self.mode_actions)
        tb = QToolBar("View", self)
        tb.setObjectName("tb_view")
        tb.setMovable(False)
        tb.addActions(self.view_actions)
        tb.addSeparator()
        tb.addActions([self.mode_actions[m] for m in ("Orbit", "Face")])  # the rest: Targets panel
        self.addToolBar(tb)
        self.toolbar = tb

    def busy(self, text: str, frac: float | None = None, paint: bool = False) -> None:
        """The loading bar at the bottom right: what is loading and how far (None: unknown).
        ``paint``: draw it now (before work that blocks the window)."""
        self.busy_label.setText(text)
        if frac is None:
            self.busy_bar.setRange(0, 0)
        else:
            self.busy_bar.setRange(0, 1000)
            self.busy_bar.setValue(int(1000 * max(0.0, min(1.0, frac))))
        self.busy_label.show()
        self.busy_bar.show()
        if paint:
            self.statusBar().repaint()

    def idle(self) -> None:
        self.busy_label.hide()
        self.busy_bar.hide()

    # --- advanced mode (phase 14) ------------------------------------------------------------

    ADV_KEY = "ui/advanced"

    @property
    def advanced(self) -> bool:
        if not hasattr(self, "_advanced"):
            from app.graphics import store

            self._advanced = str(store().value(self.ADV_KEY, "false")).lower() in ("1", "true")
        return self._advanced

    def advanced_only(self, widget):
        """Register ``widget`` as an expert setting: shown only in Advanced mode. Returns it."""
        if not hasattr(self, "_adv_widgets"):
            self._adv_widgets = []
        self._adv_widgets.append(widget)
        if not self.advanced:
            widget.setHidden(True)  # never setVisible(True) here: an unparented widget would pop up
        return widget

    MODE_KEY = "ui/mode"
    mode = "engineering"
    QUOTE_DOCKS = ("Quote", "Results")

    def set_mode(self, mode: str, save: bool = True) -> None:
        """Quick quote (sales / application engineers: the Quote steps, the 3D view and the Results
        summary) or engineering (every panel), in place (review round 2026-12-02); remembered."""
        mode = "quote" if mode == "quote" else "engineering"
        if mode == "quote":
            if self.mode != "quote":
                self._eng_advanced = self.advanced
            self.set_advanced(False, save=False)
            for title, d in self.docks.items():
                d.setVisible(title in self.QUOTE_DOCKS)
            self.docks["Quote"].raise_()
            want = min(self.quote.sizeHint().width() + 40, int(self.width() * 0.5))  # steps not cut off
            self.resizeDocks([self.docks["Quote"]], [want], Qt.Orientation.Horizontal)
        else:
            for title, d in self.docks.items():
                if title != "Guide":
                    d.setVisible(True)
            if self.mode == "quote":
                self.set_advanced(getattr(self, "_eng_advanced", self.advanced), save=False)
            self.docks["Quote"].raise_()
        self.mode = mode
        self.results.set_summary_only(mode == "quote")
        self.quote.engineering_btn.setVisible(mode == "quote")
        if self.mode_action.isChecked() != (mode == "quote"):
            self.mode_action.blockSignals(True)
            self.mode_action.setChecked(mode == "quote")
            self.mode_action.blockSignals(False)
        if save:
            from app.graphics import store

            s = store()
            s.setValue(self.MODE_KEY, mode)
            s.sync()

    def set_advanced(self, on: bool, save: bool = True) -> None:
        on = bool(on)
        self._advanced = on
        act = getattr(self, "advanced_action", None)
        if act is not None and act.isChecked() != on:
            act.setChecked(on)
        alive = []
        for wdg in getattr(self, "_adv_widgets", []):
            try:
                wdg.setHidden(not on)
            except RuntimeError:  # the widget was deleted
                continue
            alive.append(wdg)
        self._adv_widgets = alive
        if getattr(self, "tree", None) is not None:
            self.tree.rebuild()  # the Advanced overlays of a plan
            self.update_legend()  # unreached by reason
        if save:
            from app.graphics import store

            s = store()
            s.setValue(self.ADV_KEY, on)
            s.sync()

    def set_dark(self, on: bool, save: bool = True) -> None:
        from app import theme

        theme.apply(bool(on), self.view)
        if save:
            theme.save_dark(bool(on))

    def set_preset(self, name: str) -> None:
        self.view.apply_graphics(PRESETS[name])
        save_settings(name, PRESETS[name])
        self._mark_preset(name)

    def show_guide(self) -> None:
        """The user guide (docs/USER_GUIDE.md) in a dock beside the view."""
        if "Guide" not in self.docks:
            from PySide6.QtWidgets import QTextBrowser

            self.guide = QTextBrowser()
            self.guide.setOpenExternalLinks(True)
            path = ROOT / "docs" / "USER_GUIDE.md"
            text = path.read_text(encoding="utf-8") if path.is_file() else "The user guide is missing."
            self.guide.setMarkdown(text)
            dock = QDockWidget("Guide", self)
            dock.setObjectName("Guide")
            dock.setWidget(self.guide)
            self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)
            self.tabifyDockWidget(self.docks["Model"], dock)
            self.docks["Guide"] = dock
        self.docks["Guide"].show()
        self.docks["Guide"].raise_()

    def start_page(self) -> None:
        from app.start_page import StartPage

        self._start = StartPage(self)
        self._start.show()

    def graphics_settings(self) -> None:
        from app.graphics_dialog import GraphicsDialog

        GraphicsDialog(self).exec()

    def _mark_preset(self, name: str) -> None:
        for a in self.preset_group.actions():
            a.setChecked(a.text() == name)

    # --- document -------------------------------------------------------------------------

    def _title(self) -> None:
        if self.doc is None or self.doc.folder is None:
            self.setWindowTitle(f"{APP_NAME}[*]")
        else:
            ro = " (example: Save makes a copy)" if self.is_example else ""
            self.setWindowTitle(f"{self.doc.folder.name}{ro}[*] — {APP_NAME}")

    def open_dialog(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Open project folder")
        if d:
            self.open_folder(Path(d))

    def open_folder(self, folder: Path) -> bool:
        """Open a v1 or v2 project folder. A folder that cannot be opened leaves the current
        document as it is and says why."""
        if not self.maybe_save():
            return False
        self.busy(f"Opening {Path(folder).name}...", paint=True)
        try:
            try:
                doc = open_project(Path(folder))
            except ProjectError as e:
                self.idle()
                QMessageBox.warning(self, "Cannot open the project", str(e))
                return False
            self.set_document(doc)
        finally:
            self.idle()
        self.is_example = Path(folder).resolve().parent == EXAMPLES.resolve()
        self._title()
        return True

    def set_document(self, doc) -> None:
        self.undo_stack.clear()
        self.doc = doc
        doc.listeners.append(self._doc_changed)
        self.tree.set_document(doc)
        self.props.set_document(doc)
        self.view.set_document(doc)
        self.mover.attach(None)
        self.paths.document_changed()
        self.paths.process_map.reset()  # another part, tool and footprint
        self.results.refresh()
        self.update_legend()
        self.tools.document_changed()
        self.set_tool_mode("Orbit")
        self.targets.refresh()
        self.setup.refresh()
        self.jog.refresh()
        self.plan.document_changed()
        self.plan.refresh()
        self.quote.document_changed()
        self.paths.clear()
        self.real.refresh()

    def set_opacity(self, item: str, factor: float) -> None:
        """Opacity of a drawn item as a factor on its normal one (one undo step, saved)."""
        from app.undo import QtCommand
        from doc.commands import SetItem

        st = self.doc.get("view")
        op = dict(st.opacity)
        if factor >= 0.999:
            op.pop(item, None)
        else:
            op[item] = round(max(0.0, float(factor)), 3)
        new = st.model_copy(update={"opacity": op})
        self.undo_stack.push(QtCommand(SetItem(self.doc, "view", new, f"Opacity of {item}")))

    def set_frame(self, name: str, size: float | None) -> None:
        """Show coordinate frame ``name`` with axes ``size`` m long; None hides it (one undo step)."""
        from app.undo import QtCommand
        from doc.commands import SetItem

        st = self.doc.get("view")
        fr = dict(st.frames)
        if size is None:
            fr.pop(name, None)
        else:
            fr[name] = float(size)
        text = f"{'Hide' if size is None else 'Show'} {name} frame"
        self.undo_stack.push(QtCommand(SetItem(self.doc, "view", st.model_copy(update={"frames": fr}), text)))

    def _doc_changed(self, item: str) -> None:
        if item == "results":
            note = self.doc.take_note()
            if note:
                self.say(note)
        self.view.refresh(item)
        if item == "view":
            self.world_frame_action.setChecked("world" in self.doc.get("view").frames)
            if self.paths.path_view.visible != self.doc.get("view").show_paths:
                self.paths.path_view.set_visible(self.doc.get("view").show_paths)
        if item in ("part", "stayouts"):
            self.mover.follow()
        if item == "part":
            self.tools.document_changed()
        if item in ("targets", "features", "part"):
            self.targets.refresh()
            self.tools.prune_points()
        if item in ("robot", "axis", "system", "tool", "stayouts", "cycle"):
            self.setup.refresh()
        if item in ("robot", "axis", "tool"):
            self.jog.refresh()
        if item in ("results", "system", "optimizer", "targets"):
            self.plan.refresh()
        if item in ("axis", "part", "tool", "robot", "targets"):
            self.plan.frames.update_state()  # the position search needs a rail / gantry
            self.plan.tool_opt.update_state()  # needs a tool shape with a range
        self.plan.follow(item)
        self.paths.process_map.document_changed(item)
        self.quote.refresh()
        if item in ("results", "targets"):
            self.results.refresh()
        if item in ("results", "targets", "robot"):
            self.paths.document_changed(item)
        if item in ("changer", "feedback", "markers", "targets", "tool", "robot"):
            self.real.refresh()
        self.tree.rebuild()
        self.props.reload()
        self.update_legend()

    def update_legend(self) -> None:
        """The colour key follows what the view shows (review round 2026-12-02)."""
        from app import legend

        self.view.legend.set(legend.entries(self))

    def save(self) -> bool:
        if self.doc is None:
            return False
        if self.is_example or self.doc.folder is None:
            return self.save_as()
        save_project(self.doc)
        self.undo_stack.setClean()
        return True

    def save_as(self) -> bool:
        if self.doc is None:
            return False
        d = QFileDialog.getExistingDirectory(self, "Save the project in folder")
        if not d:
            return False
        dest = Path(d)
        if dest.resolve().parent == EXAMPLES.resolve():
            QMessageBox.warning(self, "Choose another folder", "The shipped examples are kept as they are.")
            return False
        save_project(self.doc, dest)
        self.is_example = False
        self.undo_stack.setClean()
        self._title()
        return True

    def maybe_save(self) -> bool:
        """True when it is fine to drop the current document (saved, discarded or nothing to lose)."""
        if self.doc is None or self.undo_stack.isClean():
            return True
        r = QMessageBox.question(
            self,
            "Unsaved changes",
            "Save the changes to this project first?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
        )
        if r == QMessageBox.StandardButton.Save:
            return self.save()
        return r == QMessageBox.StandardButton.Discard

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt name
        if self.maybe_save():
            self.view.close()
            event.accept()
        else:
            event.ignore()

    # --- part and pick tools ----------------------------------------------------------------

    def say(self, text: str) -> None:
        self.hint.setText(text)

    def set_tool_mode(self, mode: str) -> None:
        self.tools.set_mode(mode)
        self.mode_actions[mode].setChecked(True)

    def new_document(self) -> bool:
        if not self.maybe_save():
            return False
        self.set_document(Document(Project()))
        self.is_example = False
        self._title()
        return True

    def import_dialog(self) -> None:
        f, _ = QFileDialog.getOpenFileName(
            self, "Import part", "", "Parts (*.step *.stp *.stl *.obj *.ply);;All files (*)"
        )
        if f and self.import_part(Path(f)):
            self.units_dialog()  # GitHub #1: the units (and scale), with the size each gives

    def import_part(self, path: Path) -> bool:
        """Load a STEP or mesh part (one undo step). Target points are kept; group generators
        are dropped (their triangle selections belong to the old mesh)."""
        if self.doc is None:
            self.new_document()
        self.busy(f"Importing {Path(path).name}...", paint=True)
        try:
            part = import_part(self.doc, Path(path))
        except ProjectError as e:
            self.idle()
            QMessageBox.warning(self, "Cannot import the part", str(e))
            return False
        finally:
            self.idle()
        old = self.doc.project.part
        if old is not None:
            part = part.model_copy(update={"pose": old.pose})  # a new revision sits where the old one did
        cmd = SetItems(self.doc, {"part": part, "features": {}}, f"Import part {Path(path).name}")
        self.undo_stack.push(QtCommand(cmd))
        self.view.view("iso")
        self.say(f"{Path(path).name}: {len(self.doc.part_mesh().faces)} triangles")
        return True

    def clear_selection(self) -> None:
        """Esc: the surface selection, and the move handle (GitHub #11)."""
        self.tools.clear()
        self.tools.clear_points()
        self.hide_handle()

    def hide_handle(self) -> None:
        """Esc: the move handle goes and the tree row is no longer selected."""
        if self.mover.item is not None:
            self.tree.clearSelection()
            self.mover.attach(None)

    def _handle_actions(self, item_id: str) -> list:
        """Right-click on the part / a stay-out zone: Show or Hide move handle (GitHub #11)."""
        if not self.mover.movable(item_id):
            return []
        from PySide6.QtGui import QAction

        shown = self.mover.item == item_id and self.mover.gizmo.visible
        a = QAction("Hide move handle" if shown else "Show move handle", self)
        a.triggered.connect(lambda: self.mover.attach(None if shown else item_id))
        return [a]

    def _part_actions(self, item_id: str) -> list:
        if item_id != "part" or self.doc is None or self.doc.get("part") is None:
            return []
        from PySide6.QtGui import QAction

        u = QAction("Units / scale...", self)
        u.triggered.connect(lambda: self.units_dialog())
        a = QAction("Delete part...", self)
        a.triggered.connect(lambda: self.delete_part())
        return [u, a]

    def units_dialog(self) -> bool:
        """Ask the part's units and scale (GitHub #1); one undo step when they change."""
        if self.doc is None or self.doc.get("part") is None:
            return False
        from PySide6.QtWidgets import QDialog

        from app.part_units_dialog import UnitsDialog

        d = UnitsDialog(self, self.doc)
        if d.exec() != QDialog.DialogCode.Accepted:
            return False
        return self.set_part_units(*d.values())

    def set_part_units(self, units: str, scale: float) -> bool:
        from doc.part_units import rescaled, size_text

        values = rescaled(self.doc, units, scale)
        if not values:
            return False
        self.undo_stack.push(QtCommand(SetItems(self.doc, values, f"Units {units}, scale {scale:g}")))
        self.view.view("iso")
        self.say(f"Part size: {size_text(self.doc.part_mesh().extents)}")
        return True

    def delete_part(self, confirm: bool = True) -> bool:
        """Remove the part and what was made on it: target groups and points, plans and paths (GitHub
        #10). The robot, tool, system and stay-out zones stay. One undo step."""
        doc = self.doc
        if doc is None or doc.get("part") is None:
            self.say("There is no part to delete.")
            return False
        if confirm:
            n, k = len(doc.get("targets").points), len(doc.get("results"))
            ans = QMessageBox.question(
                self,
                "Delete part",
                f"Delete the part with its {n} target point(s) and {k} plan(s)?\n\n"
                "The robot, tool, system and stay-out zones stay. Edit ▸ Undo brings it all back.",
            )
            if ans != QMessageBox.StandardButton.Yes:
                return False
        from core.schema import Targets

        values = {"part": None, "targets": Targets(), "features": {}, "results": []}
        self.undo_stack.push(QtCommand(SetItems(doc, values, "Delete part")))
        self.say("Part deleted (Ctrl+Z brings it back). File ▸ Import part loads a new one.")
        return True

    def add_point(self, p, n) -> None:
        self.targets.add_point(p, n)

    def delete_points(self, p, radius, n, stroke) -> None:
        self.targets.delete_points(p, radius, n, stroke)

    def _paths_row(self):
        if self.doc is None or not self.paths.path_view.actors:
            return None
        return self.doc.get("view").show_paths

    def show_paths(self, on: bool) -> None:
        """Show / hide the built paths (model tree "Paths"); saved in the view settings, undoable."""
        from app.undo import QtCommand
        from doc.commands import SetItem

        st = self.doc.get("view")
        if st.show_paths == bool(on):
            return
        text = "Show paths" if on else "Hide paths"
        self.undo_stack.push(
            QtCommand(SetItem(self.doc, "view", st.model_copy(update={"show_paths": bool(on)}), text))
        )

    def _tree_visibility(self, item_id: str, on: bool) -> None:
        if item_id.startswith("overlay/"):  # a plan's show-on-part overlay
            self.plan.set_overlay(item_id, on)
        elif item_id == "paths":
            self.show_paths(on)
        else:
            self.view.set_visible(item_id, on)

    def _points_changed(self) -> None:
        """Picked targets (GitHub #3): drawn in the view; a clicked one selects its tree row."""
        self.view.show_point_selection(self.tools.points)
        pid = self.tools.picked
        if pid is not None:
            self.tree.select_point(pid)
            self.props.show_item(f"point/{pid}")

    def delete_selected_points(self) -> bool:
        """Delete the picked targets: one undo step; they stay deleted when the group is remade."""
        from doc.target_select import delete_ids

        if self.doc is None or not self.tools.points:
            return False
        values = delete_ids(self.doc, self.tools.points)
        if not values:
            return False
        n = len(self.tools.points)
        self.tools.clear_points()
        self.undo_stack.push(QtCommand(SetItems(self.doc, values, f"Delete {n} target(s)")))
        self.say(f"{n} target(s) deleted (Ctrl+Z brings them back).")
        return True

    def delete_key(self) -> None:
        """Delete: the picked targets, or the part when its tree row is selected."""
        if self.tools.points:
            self.delete_selected_points()
        elif self.tree.current_id() == "part":
            self.delete_part()  # asks first

    def _tree_selected(self, item_id: str) -> None:
        if item_id.startswith("point/"):
            self.tools.set_points({int(item_id.split("/", 1)[1])})
            return
        if item_id.startswith("more/"):
            self.tree.more(item_id.split("/", 1)[1])
            return
        if item_id.startswith("study/"):
            self.plan.select_key(item_id.split("/", 1)[1])
        elif item_id.startswith("targets/"):
            self.targets.select_group(item_id.split("/", 1)[1])
            self.docks["Targets"].raise_()

    # --- right-click in the 3D view (user, 2026-12-03) ------------------------------------------

    def _view_context(self, x: int, y: int) -> None:
        from PySide6.QtGui import QCursor

        self.view_menu(self.view_item_at(x, y)).exec(QCursor.pos())

    def view_item_at(self, x: int, y: int) -> str | None:
        """The tree id under display point (x, y): a target point near the cursor first."""
        from app.pick_tools import CLICK_PX
        from doc.target_select import nearest

        item = self.view.item_at(x, y)
        if item in ("part", "targets") and self.doc is not None:
            xy, front = self.tools.projected()
            i = nearest(xy, (x, y), CLICK_PX, front)
            if i is not None:
                return f"point/{self.doc.get('targets').points[i].id}"
        if item == "stops":
            shown = getattr(self.plan, "_shown", None)
            sols = self.doc.get("results") if self.doc is not None else []
            return f"study/{sols[shown[0]].key}" if shown and shown[0] < len(sols) else None
        return item

    def view_menu(self, item: str | None) -> QMenu:
        """The menu of a right-click in the view on ``item`` (None: empty space)."""
        m = QMenu(self)
        if item is None:
            m.addAction("Fit view", lambda: self.view.view("fit"))
            m.addAction("Show all", self.show_all)
            return m
        title = m.addAction(self._item_title(item))
        title.setEnabled(False)
        m.addSeparator()
        m.addAction("Properties...", lambda: self.show_properties(item))
        if self.mover.movable(item):
            shown = self.mover.item == item and self.mover.gizmo.visible
            m.addAction(
                "Hide move handle" if shown else "Show move handle",
                lambda: self.mover.attach(None if shown else item),
            )
        if item.startswith("point/"):
            pid = int(item.split("/", 1)[1])

            def delete():
                self.tools.set_points({pid})
                self.delete_selected_points()

            m.addAction("Delete target", delete)
        top = item if item.startswith("stayouts/") else item.split("/", 1)[0]
        row = self.tree._items.get(top)
        if row is not None and row.flags() & Qt.ItemFlag.ItemIsUserCheckable:
            m.addAction("Hide", lambda: self.tree.set_checked(top, False))
        m.addAction("Select in model tree", lambda: self._select_in_tree(item))
        return m

    def _item_title(self, item: str) -> str:
        if item.startswith("point/"):
            return f"Target P{item.split('/', 1)[1]}"
        if item.startswith("stayouts/"):
            i = int(item.split("/", 1)[1])
            z = self.doc.get("stayouts")[i]
            return z.name or f"Zone {i + 1}"
        if item.startswith("study/"):
            return "Plan stop markers"
        return {"axis": "External axis"}.get(item, item.capitalize())

    def _select_in_tree(self, item: str) -> None:
        if item.startswith("point/"):
            self.tree.select_point(int(item.split("/", 1)[1]))
        else:
            self.tree.select(item)

    def show_all(self) -> None:
        for k, row in self.tree._items.items():
            if row.flags() & Qt.ItemFlag.ItemIsUserCheckable and row.checkState(0) != Qt.CheckState.Checked:
                self.tree.set_checked(k, True)

    def show_properties(self, item_id: str) -> None:
        """Right-click > Properties... in the model tree: the item's properties in a window that
        stays open beside the view (not modal) and follows later picks."""
        from PySide6.QtWidgets import QDialog

        if not hasattr(self, "props_dialog"):
            d = QDialog(self)
            d.setModal(False)
            lay = QVBoxLayout(d)
            lay.addWidget(self.props)
            d.resize(360, 320)
            self.props_dialog = d
        top = item_id.split("/", 1)[0]
        name = {"axis": "External axis", "stayouts": "Stay-out zones"}.get(top, top.capitalize())
        self.props.show_item(item_id)
        self.props.show()
        self.props_dialog.setWindowTitle(
            f"Properties: {name}" + (f" {item_id.split('/', 1)[1]}" if "/" in item_id else "")
        )
        self.props_dialog.show()
        self.props_dialog.raise_()
