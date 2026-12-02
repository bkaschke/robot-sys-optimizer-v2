"""Model tree right-click ▸ *Collision geometry* (phase 14; Advanced mode): how the robot, the
tool, the external axis or the part collides (doc.extras.CollisionGeometry; core.collision_mesh)."""

from __future__ import annotations

from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QMenu

from app.undo import QtCommand
from core.collision_mesh import MODE_LABELS, MODES
from doc.commands import SetItem
from doc.extras import BodyGeom

COMPONENT = {"robot": "robot", "tool": "tool", "axis": "carrier", "part": "part"}  # tree id -> body


def collision_actions(window, item_id: str) -> list[QAction]:
    """The *Collision geometry* submenu of a tree row (none outside Advanced mode)."""
    comp = COMPONENT.get(item_id)
    doc = window.doc
    if comp is None or doc is None or not window.advanced:
        return []
    cur = doc.get("collision").bodies.get(comp, BodyGeom()).mode
    menu = QMenu(f"Collision geometry ({MODE_LABELS[cur].split(' (')[0]})", window.tree)
    group = QActionGroup(menu)
    for mode in MODES:
        a = QAction(MODE_LABELS[mode], menu)
        a.setData(mode)
        a.setCheckable(True)
        a.setChecked(mode == cur)
        a.triggered.connect(lambda _c=False, m=mode: set_geometry(window, comp, m))
        group.addAction(a)
        menu.addAction(a)
    return [menu.menuAction()]


def set_geometry(window, comp: str, mode: str) -> bool:
    doc = window.doc
    g = doc.get("collision")
    old = g.bodies.get(comp, BodyGeom())
    if old.mode == mode and comp in g.bodies:
        return False
    bodies = {**g.bodies, comp: old.model_copy(update={"mode": mode})}
    window.undo_stack.push(
        QtCommand(
            SetItem(doc, "collision", g.model_copy(update={"bodies": bodies}), f"{comp}: collides as {mode}")
        )
    )
    window.say(f"The {comp} now collides as: {MODE_LABELS[mode]}. Re-run the plan to use it.")
    return True
