"""Right-click view settings of a model tree row (review round 2026-12-02): opacity, and the
coordinate frame of the part, the robot base or the tool TCP with its size. Saved with the project
(doc item ``view``), each change one undo step."""

from __future__ import annotations

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QInputDialog

OPACITY_ITEMS = {
    "part": "the part",
    "robot": "the robot",
    "tool": "the tool",
    "axis": "the external axis",
    "targets": "the targets",
    "stayouts": "the stay-out zones",
}
FRAME_ITEMS = {"part": "part", "robot": "robot", "tool": "tool"}  # tree row -> frame name
DEFAULT_FRAME_M = 0.2


def view_actions(window, item_id: str) -> list[QAction]:
    doc = window.doc
    if doc is None:
        return []
    st = doc.get("view")
    out = []
    if item_id in OPACITY_ITEMS:
        a = QAction("Opacity...", window)
        a.triggered.connect(lambda: _ask_opacity(window, item_id))
        out.append(a)
    name = FRAME_ITEMS.get(item_id)
    if name is not None:
        shown = name in st.frames
        a = QAction("Hide coordinate frame" if shown else "Show coordinate frame", window)
        a.triggered.connect(lambda: window.set_frame(name, None if shown else DEFAULT_FRAME_M))
        out.append(a)
        if shown:
            a = QAction("Frame size...", window)
            a.triggered.connect(lambda: _ask_frame(window, name))
            out.append(a)
    if item_id == "tool":  # the robot's flange (tool0) as well as the TCP
        on = "flange" in st.frames
        a = QAction("Hide flange frame" if on else "Show flange frame", window)
        a.triggered.connect(lambda: window.set_frame("flange", None if on else DEFAULT_FRAME_M))
        out.append(a)
    return out


def _ask_opacity(window, item: str) -> None:
    cur = round(100 * window.doc.get("view").opacity.get(item, 1.0))
    v, ok = QInputDialog.getInt(
        window, "Opacity", f"Opacity of {OPACITY_ITEMS[item]} (% of normal):", cur, 5, 100, 5
    )
    if ok:
        window.set_opacity(item, v / 100)


def _ask_frame(window, name: str) -> None:
    cur = round(1000 * window.doc.get("view").frames.get(name, DEFAULT_FRAME_M))
    v, ok = QInputDialog.getInt(window, "Frame size", "Length of the frame's axes (mm):", cur, 10, 5000, 10)
    if ok:
        window.set_frame(name, v / 1000)
