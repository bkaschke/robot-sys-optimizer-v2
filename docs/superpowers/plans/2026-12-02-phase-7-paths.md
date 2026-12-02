# Phase 7: Paths & Programs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the paths of a plan, play them back, export robot programs (UR / FANUC / ABB) and see the cycle time per stop, with the same programs and cycle time as v1.

**Architecture:** `doc/paths.py` is v1's `ui/simulate.build` + `ui/sim_build` without the GUI (checker, home pick, `core.paths.trace`, motion check, `core.cycle_time.path_time`). `doc/programs.py` writes programs (`core.robot_program`) and the per-stop cycle table (CSV). `app/paths_panel.py` is the Paths & Programs dock: build settings, build in a thread, a playback slider, program export, the cycle table.

**Tech Stack:** v1 `core.paths`, `core.home_search`, `core.motion_check`, `core.cycle_time`, `core.robot_program`; PySide6.

**Spec:** `docs/superpowers/specs/2026-12-01-qt-v2-design.md` (7.3, phase 7 row of section 10).

## Global Constraints

- `doc/` never imports Qt. Parity with v1 is measured, not assumed: `scripts/v1_paths_baseline.py` runs v1's own app headless (viser, no browser) and records `bench/v1_paths.json`.
- Built paths are not saved in the project (v1 rebuilt them too); they belong to one plan and one set of targets, and are dropped when either changes.
- Commits local, no `Co-Authored-By` trailer.

## Review Focus

1. **Plan without point results** (loaded from a project): Build says to re-run the plan, nothing else happens.
2. **Targets or plan changed after a build**: the paths are dropped (playback, programs and cycle table never show paths of other targets).
3. **Several TCPs in one plan**: program export refuses with v1's message, the app keeps running.
4. **Static base** (no carrier): no carrier moves, programs have one user frame.
5. **Cancel** during a build: nothing changes and the panel can build again.

---

### Task 1: Headless path build with v1 parity

**Files:** Create `doc/paths.py`, `scripts/v1_paths_baseline.py`, `bench/v1_paths.json`, `tests/test_paths.py`

**Interfaces:**
- Produces: `PathSettings(step_mm=20, jump_deg=20, lift_mm=30, home=True, drive=True, motion_check=True, order="pattern", between="direct")`; `PathOutcome(plan, cycle: dict, times: list[float], home_q, home_note: str, key: str, targets_key: str)`; `build_paths(doc, sol, results, settings=PathSettings(), progress=None, cancelled=None) -> PathOutcome`; `cycle_of(doc, plan, times=None) -> dict`; `why_not_paths(doc, sol, results) -> str`.
- [ ] **Step 1:** Write `scripts/v1_paths_baseline.py` (run from the v1 repo with the rso2 python: load example, quick plan, `sim.build(block=True)`; record per example: samples, counts, cycle dict, `movel(` count of the URScript) for `rail_long_part` and `mobile_amr`; write `bench/v1_paths.json`. Run it.
- [ ] **Step 2: Write `tests/test_paths.py`**: `why_not_paths` with `results=None` names re-running; (slow) rail and mobile: quick plan → `build_paths` → sample count within 2 %, same issue counts, cycle total within 2 % of `bench/v1_paths.json`; `len(times) == len(plan.samples)`.
- [ ] **Step 3: Run** → fail. **Step 4: Implement.** **Step 5: Run** → pass.
- [ ] **Step 6: Commit** `v2 doc: headless path build (v1 parity)`.

### Task 2: Programs and the cycle table

**Files:** Create `doc/programs.py`, `tests/test_programs.py`

**Interfaces:**
- Consumes: `PathOutcome` (Task 1).
- Produces: `program_format(doc) -> str` (the robot's language, `core.robot_program.default_format`, else "urscript"); `export_program(doc, out: PathOutcome, fmt, folder) -> Path`; `cycle_table(doc, out) -> list[dict]` (one row per stop: stop, process, approach, joint, carrier, settle, total; then a "total" row equal to `out.cycle`); `cycle_csv(rows) -> str`.
- [ ] **Step 1: Write `tests/test_programs.py`**: rail quick plan + build: URScript `movel(` count matches v1 (`bench/v1_paths.json`); FANUC and RAPID written with one user frame per stop; `cycle_table` rows sum to the total (within 1 %); CSV header and one line per row; a plan with two TCPs raises `ValueError` naming TCPs.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass.
- [ ] **Step 5: Commit** `v2 doc: robot programs and cycle table`.

### Task 3: Paths & Programs panel

**Files:** Create `app/paths_panel.py`, `tests/test_paths_panel.py`; Modify `app/main_window.py` (dock, raised with the Paths & Programs workspace), `app/viewport.py` (`show_sample(sample)`: robot joints + base pose of a path sample)

**Interfaces:**
- Produces: `PathsPanel(window)`: settings (step, home, drive, motion check), Build / Cancel, progress, a slider over the samples with Play / Pause, format combo + *Export program...*, the cycle table + *Export CSV...*; `build(block=False) -> bool`; `go_to(i)`; `export_program(folder) -> Path | None`; `export_csv(folder) -> Path | None`; `out` (the last PathOutcome or None), dropped when results or targets change.
- [ ] **Step 1: Write `tests/test_paths_panel.py`** (gui): rail: quick plan, `build(block=True)` → slider range = samples, `go_to(k)` puts the robot at sample k's joints (`view.q`), path drawn; program export writes `rso_path.script`; cycle table rows = stops + 1; changing the targets drops `out` and empties the table; `build` with no plan says so.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass; screenshot.
- [ ] **Step 5: Commit** `v2 app: paths & programs workspace`; update `docs/STATUS.md`.
