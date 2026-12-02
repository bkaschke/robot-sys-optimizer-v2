# Phase 13: Robot settings, robot compare, axis placement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** (user, 2026-12-02: "there should also be robot settings for joint limits, speed settings etc.", "is there still a way to compare robots", "a way to find a ... rail position, gantry position"; then "finish all open tasks and phases") robot settings in the Setup panel (joint limits, typed home, cycle speeds saved with the project), comparing robots in the Studies panel, and a button that finds the rail / gantry placement.

**Architecture:** `doc/extras.py` gains `CycleSpeeds` (item "cycle", saved beside the project like the changer); `doc/cycle.py: cycle_settings(doc) -> core.cycle_time.CycleSettings` replaces the bare `CycleSettings()` in doc/paths, doc/changer, doc/programs. Setup panel *Robot settings* group: per-joint min / max (deg) and home (deg) table, *Robot defaults*, speeds form; each edit one undo step (SetItem robot / cycle). `doc/study.py` StudySpec gains `robots: list[str]` (empty = `robot`), one more product dimension and a `robot` column; Studies panel robot list with checkboxes; *Use this robot* on a row sets the project's robot (one undo step). `doc/frame.py: find_frames(doc, settings, progress, cancelled) -> list[FrameRow]` scores carrier frames with `opt.frame_place.rank_frames`, plans the distinct best few (quick preset) and returns them best first; `use_frame(doc, row)` -> {axis, results}; Plan panel *Find rail / gantry position* (rail / gantry only) in a worker, a table of frames, *Use* (one undo step: axis + its plans).

**Spec:** user requests above; design 6.1 (axis placement), 7.5 (studies take compare's place), v1 ui/frame_ui.py, ui/compare_view.py.

## Global Constraints
- Internally metres / radians; GUI mm, mm/s, deg, deg/s.
- Each user edit one undo step; plans made before a robot / limits change are out of date (robot is a study input already; cycle joins PLAN_INPUTS for cycle time).
- Commits local until the release step, no `Co-Authored-By`.

## Review Focus
1. Joint limits narrower than the home pose: refused with a message (home must lie within the limits).
2. A project saved with cycle speeds reopens with them; one without reads the defaults.
3. Robots in a study that do not fit the tool flange: a failed row with its reason, the others run.
4. Find position on a fixed base / mobile: button disabled with the reason.
5. Using a frame replaces the axis and the plans in one undo step; undo restores both.

### Task 1: Cycle speeds saved with the project
Tests: `cycle_settings(doc)` equals CycleSettings defaults for a project without the item; set `cycle` (joint_speed 0.5) → path cycle time grows; save / reopen keeps it; programs / changer use it.
### Task 2: Robot settings in the Setup panel
Tests: table rows = robot joints with URDF limits in deg; setting joint 2 max to 90 → `robot.joint_limits_deg` set, one undo step, `doc.robot_model()` upper[1] == 90 deg; home outside → refused, no command; *Robot defaults* → limits None; typed home → `home_deg`; speeds form edits `cycle` (deg/s, mm/s shown).
### Task 3: Compare robots in Studies
Tests: StudySpec(robots=[ur10e, ur20]) runs = robots x parts x tools x axes, each row carries its robot; table has a Robot column; *Use this robot* on a row sets the project's robot (one undo step).
### Task 4: Find the rail / gantry position
Tests: rail example: `find_frames` returns >= 1 row with a Base and plans, best first by cost; `use_frame` result applied as one undo step changes axis + results, undo restores; Plan panel button disabled on a fixed base with a tooltip reason; run(block) fills the frames table.
