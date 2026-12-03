"""Colour key of the 3D view (review round 2026-12-02): what the colours shown mean, as a legend box
in the view's lower left (a VTK legend: it draws inside the render window, over any view)."""

from __future__ import annotations

from app.meshes import TARGET_COLOR
from doc.colors import REASON_COLORS, REASON_LABELS, UNREACHED

MAX_STOPS = 8


def _hex(rgb) -> str:
    return "#" + "".join(f"{int(c):02x}" for c in rgb)


def entries(window) -> list[tuple[str, str]]:
    """(colour, text) for what the view shows now."""
    plan = getattr(window, "plan", None)
    doc = window.doc
    if doc is None:
        return []
    paths = getattr(window, "paths", None)
    box = getattr(paths, "process_map", None)
    if box is not None and box.on.isChecked() and paths.out is not None:
        return box.legend()  # the part painted by the process map
    sols = doc.get("results") or []
    shown = getattr(plan, "_shown", None)
    if plan is None or not shown or shown[0] >= len(sols):
        return [(TARGET_COLOR, "Target")] if doc.get("targets").points else []
    sol, colors = sols[shown[0]], shown[1]
    out = [(c, f"Stop {i + 1}") for i, c in enumerate(colors[:MAX_STOPS])]
    if len(colors) > MAX_STOPS:
        out.append(("#888888", f"... {len(colors) - MAX_STOPS} more stops"))
    if sol.unreached:
        if window.advanced:
            res = plan.point_results.get(sol.key) or {}
            reasons = sorted({getattr(res.get(int(i)), "reason", "") or "" for i in sol.unreached})
            for r in reasons:
                text = REASON_LABELS.get(r, r or "not assigned")
                out.append((REASON_COLORS.get(r, UNREACHED), f"Not reached: {text}"))
        else:
            out.append((UNREACHED, "Not reached"))
    if plan.show_cov.isChecked():
        what = plan.score_by.currentData() if window.advanced else "stop"
        if what == "stop":
            out.append(("#c8c8c8", "Part grey: not covered"))
        else:
            from doc import heatmap as hm

            label, unit, lo, hi = hm.SCORES[what]
            out += [
                (_hex(hm.colour(0.0)), f"{label}: {lo:g} {unit} or less"),
                (_hex(hm.colour(0.5)), f"{label}: {(lo + hi) / 2:g} {unit}"),
                (_hex(hm.colour(1.0)), f"{label}: {hi:g} {unit} or more"),
                (_hex(hm.UNSCORED), "Not scored"),
            ]
    return out


class ViewLegend:
    """The legend box of ``plotter``; ``set(entries)`` redraws it, ``setVisible`` switches it."""

    def __init__(self, plotter):
        self.plotter = plotter
        self.entries: list[tuple[str, str]] = []
        self.on = True
        self._actor = None

    def text(self) -> str:
        return "\n".join(t for _c, t in self.entries)

    def isVisible(self) -> bool:  # noqa: N802 - reads like the Qt widgets beside it
        return self.on and bool(self.entries) and self._actor is not None

    def setVisible(self, on: bool) -> None:  # noqa: N802
        self.on = bool(on)
        self._draw()

    def set(self, entries: list[tuple[str, str]]) -> None:
        if entries == self.entries and (self._actor is not None) == (self.on and bool(entries)):
            return
        self.entries = list(entries)
        self._draw()

    def _draw(self) -> None:
        if self._actor is not None:
            self.plotter.remove_legend(render=False)
            self._actor = None
        if self.on and self.entries:
            n = len(self.entries)
            self._actor = self.plotter.add_legend(
                labels=[[t, c] for c, t in self.entries],
                bcolor=(0.12, 0.13, 0.15),
                border=False,
                size=(0.24, min(0.6, 0.045 * n)),
                loc="lower left",
                face="rectangle",
            )
        self.plotter.render()
