# Phase 11: Costs, Coverage, Stop Markers, Target Tools Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** (user, 2026-12-02) edit the planner's cost weights in the Plan panel; show on the part the area each stop covers (the tool's path stripe, else the nearest-target area), in the stop's colour with a shade per arm configuration; show a numbered marker and a see-through robot + carriage at every stop; move Brush / Fill / Add / Delete points from the toolbars into the Targets panel.

**Architecture:** `doc/coverage.py` (no Qt) labels part triangles with (stop, shade): `from_paths(doc, out, width_m)` around the process samples' TCP points, `from_targets(doc, sol, res)` by nearest assigned target; the part mesh is subdivided so a stripe is never coarser than a quarter of its width. `doc/ghosts.py` gives per stop the base pose (`core.export.station_pose`), carrier values and a joint pose (the first point's IK solution, else home). The viewport draws an overlay (`show_coverage`) and stop markers / ghosts (`show_stops`). Plan panel: a *Costs* group (one spin box per `Weights` field, undoable) and a *Show* group (coverage, markers, ghosts).

**Tech Stack:** numpy, scipy cKDTree, trimesh, pyvista, PySide6.

**Spec:** user requests in conversation (2026-12-02); design 6.4 (ghosts for stops), v1 cost weights (core.schema.Weights).

## Global Constraints

- Display only: no plan changes from coverage / markers / ghosts. Cost edits are one undo step each and mark older plans out of date.
- `doc/` stays Qt-free.
- Commits local until the user asks to push; no `Co-Authored-By` trailer.

## Review Focus

1. **A plan loaded from a project (no joint solutions)**: coverage falls back to targets with one shade per stop; ghosts use the home pose.
2. **A tool without scan width**: the stripe width is the target spacing.
3. **Changing the plan selection or the targets** clears / redraws the overlay (no stale colours).
4. **Thin parts**: the stripe does not paint the back face (normal check).
5. **Mouse tool buttons** in the Targets panel stay in step with the mode (one checked).

---

### Task 1: Cost weights in the Plan panel
**Files:** Modify `app/plan_panel.py`; Create `tests/test_plan_costs.py`
- Produces: `PlanPanel.costs: dict[str, QDoubleSpinBox]` (every `Weights` field, label + tooltip), `set_weight(name, value) -> bool` (one undo step: SetItem optimizer), `reset_weights()`; values reload on document change.
- [ ] Test: set stations weight 20 → `doc.get("optimizer").weights.stations == 20`, one undo entry, undo restores 5; an earlier plan becomes out of date; reset gives defaults. Commit `v2 app: cost weights in the Plan panel`.

### Task 2: Coverage on the part
**Files:** Create `doc/coverage.py`, `tests/test_coverage.py`; Modify `app/viewport.py`, `app/plan_panel.py`
- Produces: `Coverage(mesh, stop: ndarray[int] (-1 = none), shade: ndarray[int])`; `from_targets(doc, sol, res=None)`; `from_paths(doc, out, width_m=None)`; `stripe_width(doc, out) -> float`; `colors(cov, stop_colors) -> (n, 3) uint8` (shade k lightens/darkens the stop colour); `Viewport.show_coverage(mesh, face_rgb | None)`; Plan panel *Show coverage* (tool path when the Paths panel has paths of this plan, else nearest target).
- [ ] Test: rail example quick plan: from_targets paints >0 triangles, every painted triangle's stop is the stop of a target within reach; from_paths paints only near process samples, nothing on faces pointing away; no scan width → width = spacing; two configs at one stop → two shades; viewport overlay actor appears and goes on plan change. Commit `v2: coverage on the part`.

### Task 3: Stop markers and robot ghosts
**Files:** Create `doc/ghosts.py`, `tests/test_ghosts.py`; Modify `app/viewport.py`, `app/plan_panel.py`
- Produces: `StopPose(index, T_world_base, carrier, q)`; `stop_poses(doc, sol, res=None)`; `Viewport.show_stops(poses, colors, markers=True, ghosts=False)`; Plan panel *Stop markers*, *Robot ghosts*.
- [ ] Test: one pose per stop, base = `station_pose`; q from the first assigned point's result else home; markers: one disc + label per stop; ghosts: robot link actors × stops, see-through; cleared with the plan. Commit `v2: stop markers and robot ghosts`.

### Task 4: Target editing tools in the Targets panel
**Files:** Modify `app/main_window.py`, `app/targets_panel.py`; Create `tests/test_target_tools.py`
- Produces: toolbars keep Orbit and Face; Targets panel *Edit on the part* row: Brush +, Brush −, Fill +, Fill −, Add point, Delete points (tool buttons on the same actions, so one is checked at a time).
- [ ] Test: Quote / Layout toolbars hold no Brush / Fill / Add / Delete actions; the Targets panel buttons set the mode and show checked; Orbit on the toolbar unchecks them. Commit `v2 app: target tools in the Targets panel`; update docs/USER_GUIDE.md, docs/STATUS.md.
