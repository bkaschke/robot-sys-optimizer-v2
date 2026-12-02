# Phase 14: v1 feature parity + Advanced mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** (user, 2026-12-02: "Let's build the missing features first ... option 1. It needs to be there. There should also be a way to toggle advanced mode on and off to reveal more settings similar to settings that were available in viser but only what is actually needed.") Every v1 feature the v2 design marked *Keep* (spec §8) that v2 does not yet offer, and an Advanced mode switch.

**Architecture:** The math is already in `core/` and `opt/` (carried over in phase 1). Each task adds a headless `doc/` entry point (tested without Qt) and its GUI in `app/`. Expert settings sit in widgets registered with `MainWindow.advanced_only(widget)`: hidden unless View ▸ Advanced mode is on (saved in `app.graphics.store()`).

**Spec:** `docs/superpowers/specs/2026-12-01-qt-v2-design.md` §8 (Keep rows), v1 `docs/USER_GUIDE.md` §4 (what each feature does), v1 `ui/*` (how it was wired).

## Global Constraints
- Internally m / rad; GUI mm / deg. Each user edit one undo step. Long runs in a worker thread with the loading bar (`MainWindow.busy`).
- Advanced mode off: the panels show what phase 13 shows (beginner view unchanged).
- Commits local, no `Co-Authored-By`. Tests per file (cv2 / ortools DLL clash in combined runs).

## Review Focus
1. Advanced widgets hidden at start when the saved setting is off, shown when on; a panel built later still follows the switch.
2. Tool optimizer on a tool whose extension has no free range: refused with the reason, nothing runs.
3. Using a tool design replaces tool + plans in one undo step; undo restores both.
4. Planner options (refinement method, edge points, robust) change the PlanRequest only in Advanced mode; with it off the presets behave as before.
5. A URDF robot without an analytic IK: allowed for display / jog / check, planner refuses with the reason.

### Task 1: Advanced mode switch
View ▸ Advanced mode (Ctrl+Shift+A, checkable, saved); `MainWindow.advanced: bool`, `set_advanced(on, save=True)`, `advanced_only(widget) -> widget`. Tests: registered widget hidden when off / shown when on; setting persists across windows.
### Task 2: Parametric tool (shape, ranges) and tool library save
Setup ▸ End effector ▸ *Tool shape* (advanced): extension type, per-key min / max (mm / deg) and nominal, tube radius; *Save to library*. `doc/tool_shape.py`: `active_keys(ext)`, `set_range(ee, key, lo, hi)`. Tests: range edit one undo step, validation (min > max refused), saved yaml reloads.
### Task 3: Tool geometry optimizer (generative end effector design)
`doc/tool_opt.py`: `why_not_tool_opt(doc)`, `ToolOptRequest`, `optimize_tool(doc, req, progress, cancelled) -> GeometryResult`, `use_design(doc, design) -> {"tool", "results"}`. Plan panel *Tool shape* group: Optimize (length tolerance; advanced: shape method, objective weighted / Pareto, loop, evaluations), designs table, coverage-vs-length line, *Use this design*. Tests: rail example with a straight tool range → designs, best reaches more or equal and is not longer than needed; use_design one undo step; no free range → refused.
### Task 4: Planner advanced options
Plan panel Advanced group: refinement method (opt.methods), zoning, connected areas, candidate step, require every point / one configuration per group, include edge points in the optimization, robust objective. `PlanRequest` grows the fields; `settings_for` passes them plus the project's cycle speeds and reduced-speed zones. Tests: request fields reach PlannerSettings; edge points add targets; defaults unchanged.
### Task 5: Tolerance Monte Carlo
`doc/tolerance.py: tolerance_check(doc, sol, settings) -> summary rows`; Plan panel (advanced) *Tolerance check* on the shown plan: offsets (part xyz / rpy, base), samples, result per point (worst case, % reached). Tests: zero tolerance → all reached as the plan; big offsets → fewer.
### Task 6: Colour by score (base placement heatmap + part heatmap)
`doc/heatmap.py: base_scores(doc, step) -> grid`, `part_scores(doc) -> per point`. Show on the part: *Reach score* (part points coloured by how many base positions reach them), *Base placement* (floor grid coloured by targets reached). Tests: scores shape, better near the part; viewport overlay actors.
### Task 7: Station areas, no two neighbours alike
Coverage colours from a graph colouring of the stop-area adjacency (`doc.colors.area_colors`); option in Show on the part. Tests: adjacent stops never share a colour.
### Task 8: Reduced-speed zones and reach envelope
Stay-out zones get a kind: keep out / reduced speed (speed %); Setup list shows both; viewport draws speed zones yellow. *Reach envelope* toggle (sphere / torus of the arm's reach at the base, every stop). Tests: speed zone slows path cycle; envelope actor present.
### Task 9: Robot from a URDF
Setup ▸ Robot ▸ *Import URDF...* (folder or .zip): copies into the project's assets, sets robot.urdf / flange link. Tests: generic URDF loads, robot_model nq; planner refuses non-analytic IK with reason.
### Task 10: Refine part mesh and per-group tolerances
Targets ▸ *Refine mesh* (advanced, max edge mm) and a group's position / angle tolerances editable (advanced). Tests: refined mesh has more faces, targets keep; tolerance edit one undo step.
### Task 11: Paths advanced options and coordinated motion
Paths panel Advanced: free tool spin, smoothing, point order (pattern / GTSP), between-stop moves, timing (TOPP / trapezoid), coordinated carrier motion. Tests: options reach PathSettings / build; coordinated changes the program.
### Task 12: User-frame CSV
Paths ▸ Export ▸ *User frames CSV* (core.userframe) per stop, robot-dependent format. Tests: file rows = stops, values match stop poses.
### Task 13: Collision geometry per body
Model tree right-click ▸ *Collision geometry* (advanced) per robot / tool / carrier body: auto, same as visual, reduce triangles, convex hull, wrap (core.collision_config). Tests: setting saved, checker uses it.
### Task 14: Builder parity
Builder: contact links / faces per TCP, frames from STEP coordinate systems, collision preview + *Check*, *Open package...*. Tests: contacts saved in package, reopened package round-trips.
