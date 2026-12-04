"""The model tree (design 7.1): the document's items like a CAD feature tree. A tick shows or hides
an item in the 3D view; a study whose inputs changed shows a warning icon and says which (design
6.2: out of date marks, never a block)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QStyle, QTreeWidget, QTreeWidgetItem

ROLE = Qt.ItemDataRole.UserRole
PAGE = 200  # a target group lists this many of its points at a time
NAMES = {
    "part": "the part",
    "targets": "targets",
    "robot": "the robot",
    "tool": "the tool",
    "axis": "the external axis",
    "stayouts": "stay-out zones",
    "optimizer": "optimizer settings",
}


class ModelTree(QTreeWidget):
    item_selected = Signal(str)  # item id: "part", "targets/<group>", "study/<key>", ...
    visibility_changed = Signal(str, bool)
    properties_requested = Signal(str)  # right-click > Properties...
    delete_requested = Signal(str)  # the Delete key on a row (GitHub #10: the part)
    selection_cleared = Signal()  # nothing selected any more (GitHub #11: the move handle goes)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.doc = None
        self._items: dict[str, QTreeWidgetItem] = {}
        self._hidden: set[str] = set()
        self._building = False
        self.extra_actions = None  # fn(item_id) -> [QAction] (the window adds its own entries)
        self.overlays = None  # fn() -> [(item id, text, shown)]: the plans' show-on-part rows
        self.paths_row = None  # fn() -> shown, or None while no paths are built (GitHub #7)
        self._pages: dict[str, int] = {}  # group -> how many of its points are listed (GitHub #3)
        self.itemSelectionChanged.connect(self._selected)
        self.itemChanged.connect(self._changed)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)

    def set_document(self, doc) -> None:
        self.doc = doc
        self._hidden.clear()
        self.rebuild()

    # --- building -------------------------------------------------------------------------

    def _add(
        self,
        parent,
        item_id: str,
        text: str,
        checkable: bool = False,
        tip: str = "",
        checked: bool | None = None,
    ) -> QTreeWidgetItem:
        it = QTreeWidgetItem([text])
        it.setData(0, ROLE, item_id)
        if tip:
            it.setToolTip(0, tip)
        if checkable:
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            hidden = item_id in self._hidden if checked is None else not checked
            it.setCheckState(0, Qt.CheckState.Unchecked if hidden else Qt.CheckState.Checked)
        (parent.addChild if parent is not None else self.addTopLevelItem)(it)
        self._items[item_id] = it
        return it

    def rebuild(self) -> None:
        """Re-read the document (cheap: a few dozen rows); keeps the selection and open folders."""
        sel = self.current_id()
        self._building = True
        self.clear()
        self._items = {}
        doc = self.doc
        if doc is None:
            self._building = False
            return
        p = doc.project
        part = p.part.mesh.replace("\\", "/").rsplit("/", 1)[-1] if p.part else "none"
        self._add(None, "part", f"Part  {part}", checkable=p.part is not None)
        tg = self._add(None, "targets", f"Targets  ({len(p.targets.points)})", checkable=True)
        counts: dict[str, int] = {}
        for pt in p.targets.points:
            counts[pt.group] = counts.get(pt.group, 0) + 1
        by_group: dict[str, list[int]] = {}
        for pt in p.targets.points:
            by_group.setdefault(pt.group, []).append(pt.id)
        groups_rows = []
        for g in p.targets.groups:
            frozen = "  (frozen)" if g.name in doc.frozen_groups else ""
            tip = "Points kept as made in v1; regenerate them to edit the settings." if frozen else ""
            gi = self._add(tg, f"targets/{g.name}", f"{g.name}  ({counts.get(g.name, 0)}){frozen}", tip=tip)
            ids = by_group.get(g.name, [])
            page = self._pages.get(g.name, PAGE)
            for pid in ids[:page]:  # its points, a page at a time (GitHub #3)
                self._add(
                    gi,
                    f"point/{pid}",
                    f"P{pid}",
                    tip="Click: select it in the view; Properties: x y z, rx ry rz",
                )
            if len(ids) > page:
                more = min(PAGE, len(ids) - page)
                self._add(gi, f"more/{g.name}", f"... {len(ids) - page} more (click to list {more} more)")
            groups_rows.append(gi)
        robot = (p.robot.name or p.robot.urdf) if p.robot else "none"
        self._add(None, "robot", f"Robot  {robot}", checkable=p.robot is not None)
        tool = p.end_effector.name if p.end_effector else "none"
        self._add(None, "tool", f"Tool  {tool}", checkable=p.end_effector is not None)
        axis = p.base.carrier if p.base.mode == "movable" else "none (fixed base)"
        self._add(None, "axis", f"External axis  {axis}", checkable=True)
        so = self._add(None, "stayouts", f"Stay-out zones  ({len(p.stayouts)})", checkable=bool(p.stayouts))
        from doc.safety import label

        for i, z in enumerate(p.stayouts):  # select one to move it with the handle
            self._add(so, f"stayouts/{i}", label(z))
        st = self._add(None, "studies", f"Plans  ({len(p.results)})")
        warn = self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxWarning)
        for sol in p.results:
            it = self._add(st, f"study/{sol.key}", sol.label or sol.key)
            changed = doc.out_of_date(sol.key)
            if changed == ["v1"]:
                it.setIcon(0, warn)
                it.setToolTip(0, "From v1 — re-run to check it against v2.")
            elif changed:
                it.setIcon(0, warn)
                what = ", ".join(NAMES.get(c, c) for c in changed)
                it.setToolTip(0, f"Out of date: {what} changed ({', '.join(changed)}) — re-run.")
            else:
                it.setToolTip(0, "Up to date.")
        if p.results and self.overlays is not None:  # only while there is a plan to show
            sh = self._add(st, "overlays", "Show on the part", tip="For the plan selected above.")
            for k, text, on in self.overlays():
                self._add(sh, k, text, checkable=True, checked=on)
        on = self.paths_row() if self.paths_row is not None else None
        if on is not None:
            self._add(
                None, "paths", "Paths", checkable=True, checked=on, tip="The built paths in the 3D view."
            )
        self.expandAll()
        for gi in groups_rows:  # point lists stay closed unless a point in them is selected
            if (
                not (sel or "").startswith("point/")
                or self._items.get(sel) is None
                or self._items[sel].parent() is not gi
            ):
                gi.setExpanded(False)
        if sel in self._items:
            self.setCurrentItem(self._items[sel])
        self._building = False

    # --- selection and visibility -----------------------------------------------------------

    def current_id(self) -> str | None:
        it = self.currentItem()
        return it.data(0, ROLE) if it is not None else None

    def select(self, item_id: str) -> None:
        self.setCurrentItem(self._items[item_id])

    def more(self, group: str) -> None:
        """List the next page of a group's points."""
        self._pages[group] = self._pages.get(group, PAGE) + PAGE
        self.rebuild()

    def select_point(self, pid: int) -> None:
        """Select a target's row (the view picked it), listing enough of its group first."""
        k = f"point/{pid}"
        if k not in self._items and self.doc is not None:
            pts = self.doc.get("targets").points
            pt = next((q for q in pts if q.id == pid), None)
            if pt is None:
                return
            i = [q.id for q in pts if q.group == pt.group].index(pid)
            self._pages[pt.group] = (i // PAGE + 1) * PAGE
            self.rebuild()
        if k in self._items:
            it = self._items[k]
            it.parent().setExpanded(True)
            self.blockSignals(True)
            self.setCurrentItem(it)
            self.blockSignals(False)
            self.scrollToItem(it)

    def set_checked(self, item_id: str, on: bool) -> None:
        self._items[item_id].setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def context_actions(self, item_id: str) -> list[QAction]:
        """The right-click menu of a tree row: Properties..., and Show / Hide for a drawn item."""
        props = QAction("Properties...", self)
        props.triggered.connect(lambda: self.properties_requested.emit(item_id))
        out = [props]
        it = self._items.get(item_id)
        if it is not None and it.flags() & Qt.ItemFlag.ItemIsUserCheckable:
            on = it.checkState(0) == Qt.CheckState.Checked
            a = QAction("Hide" if on else "Show", self)
            a.triggered.connect(lambda: self.set_checked(item_id, not on))
            out.append(a)
        if self.extra_actions is not None:
            out += self.extra_actions(item_id)
        return out

    def keyPressEvent(self, e) -> None:  # noqa: N802 - Qt override
        if e.key() == Qt.Key.Key_Delete and (k := self.current_id()):
            self.delete_requested.emit(k)
            return
        super().keyPressEvent(e)

    def _menu(self, pos) -> None:
        it = self.itemAt(pos)
        if it is None:
            return
        self.setCurrentItem(it)
        m = QMenu(self)
        m.addActions(self.context_actions(it.data(0, ROLE)))
        m.exec(self.viewport().mapToGlobal(pos))

    def _selected(self) -> None:
        if self._building:
            return
        if not self.selectedItems():
            self.selection_cleared.emit()
        elif k := self.current_id():
            self.item_selected.emit(k)

    def _changed(self, it: QTreeWidgetItem, col: int) -> None:
        if self._building or not (it.flags() & Qt.ItemFlag.ItemIsUserCheckable):
            return
        k = it.data(0, ROLE)
        on = it.checkState(0) == Qt.CheckState.Checked
        (self._hidden.discard if on else self._hidden.add)(k)
        self.visibility_changed.emit(k, on)
