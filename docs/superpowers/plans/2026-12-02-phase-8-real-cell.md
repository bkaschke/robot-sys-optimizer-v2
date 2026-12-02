# Phase 8: Tool Changer, Controller Feedback, Fiducial Markers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Plans with several end effectors and a tool changer (7.7), controller feedback that overrides the model and re-plans (7.9), and printable 1:1 fiducial markers at mobile stations (7.8).

**Architecture:** Three new project items kept beside the project (like `system`): `changer`, `feedback`, `markers` (`doc/extras.py`, generic sidecar support in `Document` and `doc/files.py`). Each feature is a pure `doc/` module (`changer.py`, `feedback.py`, `fiducials.py`) on top of `doc.plan.plan`; one dock, *Real cell*, drives all three.

**Tech Stack:** v1 `core` / `opt` through `doc.plan`; OpenCV `cv2.aruco` (5.x, in rso2); Pillow for 1:1 PDF pages; PySide6.

**Spec:** `docs/superpowers/specs/2026-12-01-qt-v2-design.md` (7.7, 7.8, 7.9; phase 8 row of section 10).

## Global Constraints

- `doc/` never imports Qt. Markers print 1:1: the PDF page is A4 at a stated dpi and the marker's printed edge equals its size in mm (checked by decoding the page).
- The feedback CSV is a documented format: `station,target,reached,reason,j1..j6` (one row per station and target; `reached` is `1` / `0`, empty = not tested).
- Commits local, no `Co-Authored-By` trailer.

## Review Focus

1. **One tool only in the changer list**: the changer planner gives the ordinary plan (no changes, no change time).
2. **Feedback rows for targets or stations that do not exist**: ignored and counted in the import message, never a crash.
3. **A re-plan where every station still works**: same stations, overrides recorded.
4. **Marker ids**: unique per plan, within the dictionary's size (an error naming the dictionary when there are more stations than ids).
5. **Unsaved / example project**: exports ask for a folder, never write into the repo's examples.

---

### Task 1: Extra project items

**Files:** Create `doc/extras.py`, `tests/test_extras.py`; Modify `doc/document.py`, `doc/files.py`

**Interfaces:**
- Produces: `ChangerSettings(tools: list[str] = [], allowed: dict[str, list[str]] = {}, rack_xyz=(0,0,0), change_s=15.0)`; `Feedback(rows: list[FeedbackRow] = [], source: str = "")` with `FeedbackRow(station: int, target: int, reached: bool, reason: str = "", q: list[float] | None = None)`; `MarkerSettings(kind="apriltag_36h11", size_mm=150.0, offset_xy_mm=(0, -600), first_id=0)`; `EXTRAS = {"changer": ChangerSettings, "feedback": Feedback, "markers": MarkerSettings}`. `Document.get/set/validate/item_hash` accept them; `changer` and `feedback` are study inputs; files save and reopen them in `rso2.json`.
- [ ] **Step 1: Test**: defaults from `get`; `set` validates (negative `change_s` raises); save → open round trip keeps all three; changing `changer` makes a recorded study out of date.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass. **Step 5: Commit** `v2 doc: changer, feedback and marker items`.

### Task 2: Tool changer planning

**Files:** Create `doc/changer.py`, `tests/test_changer.py`

**Interfaces:**
- Consumes: `doc.plan.plan`, `ChangerSettings`.
- Produces: `with_tool(doc, tool_name, groups=None) -> Document` (a copy with that end effector and only those target groups); `ChangerOutcome(parts: list[tuple[str, Solution, dict]], assignment: dict[str, str], changes: int, change_time_s: float, cost: float, cycle_s: float | None)`; `plan_with_changer(doc, req, progress=None, cancelled=None) -> ChangerOutcome`.
- Algorithm: tools = project tool + changer tools (unique). Group → tool: a group's `allowed` list when given, else the tool that reaches most of its points in a quick plan of all groups per tool (ties: the project tool). Then one plan (the request's preset) per used tool on its groups; parts in tool order. `changes = len(parts) - 1`; change time = changes × (`change_s` + carrier time to the rack and back, `trapezoid` of the distances from the last stop to the rack and from the rack to the next first stop, carrier speed; 0 travel for a static base). `cost` = sum of part costs; `cycle_s` = sum of part cycles + change time.
- [ ] **Step 1: Test**: rail example split into two groups (x < 0, x >= 0), changer tools `scanner`, allowed `{left: [orbital_sander], right: [scanner]}` → 2 parts, 1 change, change time ≥ `change_s`, cycle = parts + change time; one tool only → 1 part, 0 changes.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass. **Step 5: Commit** `v2 doc: tool changer plans`.

### Task 3: Controller feedback

**Files:** Create `doc/feedback.py`, `tests/test_feedback.py`, `docs/FEEDBACK_CSV.md`

**Interfaces:**
- Produces: `reach_test(doc, sol, results, fmt, folder) -> list[Path]` (one program per station moving to each assigned target, from `core.robot_program` on a one-sample-per-target path, plus `reach_test_template.csv` prefilled with station and target, `reached` empty); `read_feedback(path) -> tuple[Feedback, list[str]]` (rows, problems); `disagreements(sol, fb) -> list[FeedbackRow]` (rows where the controller disagrees with the plan); `replan_with_feedback(doc, sol, fb, req, progress=None, cancelled=None) -> Solution` (stations keep their points except refused ones; refused points are planned again on their own, avoiding the refusing stations; reached-overrides for unreached points are added to their station).
- [ ] **Step 1: Test**: rail quick plan → `reach_test` writes 2 programs + template; a feedback CSV refusing 3 targets of station 1 (and one row for target 999) → `read_feedback` reports one problem; re-plan: none of the 3 at station 1, all 25 reached, the other station kept; a CSV refusing nothing → same stations.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass. **Step 5: Commit** `v2 doc: controller feedback and re-plan`.

### Task 4: Fiducial markers

**Files:** Create `doc/fiducials.py`, `tests/test_fiducials.py`

**Interfaces:**
- Produces: `KINDS` (`aruco_4x4_50`, `aruco_5x5_100`, `aruco_6x6_250`, `apriltag_16h5`, `apriltag_25h9`, `apriltag_36h11`, `charuco_5x7`); `markers(doc, sol, s: MarkerSettings) -> list[Marker]` with `Marker(id, station, T_world_marker)` (on the floor at the stop, offset in the base frame, yaw of the stop); `marker_pdf(s, marker, path, dpi=300)` (A4, 1:1, id and size printed); `layout_svg(doc, sol, ms) -> str` (top view: part footprint, stops, markers, mm grid); `poses_csv(doc, ms) -> str` (id, station, x, y, z, yaw_deg in the part frame); `export_markers(doc, sol, s, folder) -> list[Path]`.
- [ ] **Step 1: Test**: mobile example quick plan → one marker per station, ids `first_id..`; the PDF page decoded back with `cv2.aruco` finds the id and its edge is `size_mm` at the dpi (±1 px); too many stations for `apriltag_16h5` raises naming it; CSV has one row per marker; the SVG names every station.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass. **Step 5: Commit** `v2 doc: fiducial markers (1:1 PDFs, layout, poses)`.

### Task 5: Real cell panel

**Files:** Create `app/real_cell_panel.py`, `tests/test_real_cell_panel.py`; Modify `app/main_window.py`, `app/plan_panel.py` (a changer plan when the changer lists tools)

**Interfaces:**
- Produces: `RealCellPanel(window)` with three groups: *Tool changer* (tool list, change time, rack position, Plan with changer), *Controller feedback* (Export reach test..., Import results..., disagreements count, Re-plan), *Station markers* (type, size, offset, Export markers...).
- [ ] **Step 1: Test** (gui): rail: set changer tools and allowed groups, Plan → results hold both parts labelled with their tool and the status names the change time; feedback import → re-plan pushes new results (one undo step); mobile: export markers to tmp writes PDFs + layout + CSV.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass; screenshot. **Step 5: Commit** `v2 app: real cell panel`; update `docs/STATUS.md`.
