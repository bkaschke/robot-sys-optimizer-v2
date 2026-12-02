# Phase 9: Builder Workspace and Multi-Run Studies Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Builder workspace makes tools, rails, gantries, mobile robots and part packages as v1's package builder did (same URDF / package.yaml), and a multi-run study runs one cell over parts × tools × axis types in worker processes, resumable, with a results table whose rows open each run.

**Architecture:** `doc/builder.py` is v1's `ui/package_builder` editing logic without the GUI (a `Package` edited by named steps, written by `core.urdf_package.write_package`, turned into project items by `to_tool` / `to_base`). `doc/study.py` builds each run's project (part placed for the axis type, targets on the part's upward faces, tool, carrier sized to the part), plans it in a worker process and saves the run as a project folder with `run.json`. `app/builder_panel.py` and `app/study_panel.py` are the docks.

**Tech Stack:** v1 `core.urdf_package`, `core.part_package`; `concurrent.futures.ProcessPoolExecutor` (spawn); PySide6.

**Spec:** `docs/superpowers/specs/2026-12-01-qt-v2-design.md` (7.5, section 8 *Package builder: merge*, phase 9 row of section 10).

## Global Constraints

- `doc/` never imports Qt. A study run is a separate process (one planner each); a study folder holds one project folder per run plus `study.json`; finished runs are kept and skipped on restart.
- Builder parity is measured: `scripts/v1_builder_baseline.py` replays the same steps in v1's builder and records `bench/v1_builder/<kind>/`.
- Commits local, no `Co-Authored-By` trailer.

## Review Focus

1. **A run that fails** (part cannot be loaded, planner error): the row says why; the other runs go on.
2. **Resume**: rerunning a study skips runs with a `run.json`; a half-written run (no `run.json`) is redone.
3. **Builder kind change** keeps parts, remapping stages (v1 `_set_kind`).
4. **Duplicate part names** get `_2`, `_3` (v1 `_add`).
5. **Use in project** is one undo step and refuses an invalid package with the reason (`core.urdf_package.check`).

---

### Task 1: Builder model with v1 parity

**Files:** Create `doc/builder.py`, `tests/test_builder.py` (`scripts/v1_builder_baseline.py`, `bench/v1_builder/` already recorded)

**Interfaces:**
- Produces: `Builder(kind="tool", name="my_tool")` with `pkg`; `set_kind(kind)`, `rename(name)`, `add(part) -> Part`, `set_part(i, part)`, `remove(i)`, `set_tcps(frames)`, `set_travel(x=None, y=None, lift=None)`, `add_mobile_base()`, `add_vertical_stage(mast_height, travel)`, `check() -> list[str]`, `write(dest, mesh_dir=None) -> Path`, `use(doc, dest) -> dict` (item values: `{"tool": EndEffector}` or `{"axis": Base, "system": ...}`).
- [ ] **Step 1: Test**: replay `scripts/v1_builder_baseline.STEPS` with `Builder` → URDF and package.yaml text equal to `bench/v1_builder/<kind>/`; duplicate names; `set_kind("gantry")` remaps stages; `use` of the rail package gives a movable rail base.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass. **Step 5: Commit** `v2 doc: builder model (v1 parity)`.

### Task 2: Builder panel

**Files:** Create `app/builder_panel.py`, `tests/test_builder_panel.py`; Modify `app/main_window.py` (Builder dock, raised with the Builder workspace)

**Interfaces:**
- Produces: `BuilderPanel(window)`: kind, name, parts list (Add box / cylinder / mesh..., Remove), part fields (stage, size or radius/height, position mm, rpy deg), TCP list (tools), travel (rail / gantry / lift), mobile presets, *Save package...*, *Use in project*; preview actors in the viewport (`self.preview`), drawn at the origin.
- [ ] **Step 1: Test** (gui): make the rail package by the panel's methods, preview has one actor per part, `save(tmp)` writes the URDF, `use()` puts the rail in the project as one undo step.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass; screenshot. **Step 5: Commit** `v2 app: builder workspace`.

### Task 3: Multi-run studies (headless)

**Files:** Create `doc/study.py`, `tests/test_study.py`, `scripts/run_study.py`

**Interfaces:**
- Produces: `StudySpec(robot="ur20", parts: list[str], tools: list[str], axes: list[str], preset="quick", spacing_mm=400.0, max_stations=6)`; `Run(index, part, tool, axis, key)`; `runs(spec) -> list[Run]`; `make_run_doc(spec, run) -> Document` (part on the floor: rail — beside the rail, centred on its travel; gantry / floor_xy / mobile / static — centred; travel sized to the part; targets = grid on faces with normal z > 0.7); `run_one(spec, run, folder) -> dict` (saves the run project + `run.json`: stations, reached, total, cycle_s, cost, seconds, error); `run_study(spec, folder, workers=…, progress=None, cancelled=None) -> list[dict]` (skips finished runs); `estimate_s(spec) -> float`; `table_csv(rows) -> str`.
- [ ] **Step 1: Test**: `runs` = product in order; `make_run_doc` for spar × rail puts the part beside the rail with targets on its top; a run whose part is missing gives a row with `error` and the others finish; resume skips a run with `run.json` (fake runner); (slow) spar × 2 tools × (rail, gantry) with 2 workers → 4 rows, each folder opens with `open_project` and has results.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass. **Step 5: Commit** `v2 doc: multi-run studies`.

### Task 4: Study panel and the mandrel study

**Files:** Create `app/study_panel.py`, `tests/test_study_panel.py`; Modify `app/main_window.py`; record `bench/study_mandrels.csv` with `scripts/run_study.py`

**Interfaces:**
- Produces: `StudyPanel(window)`: parts list (*Add parts...*, *Add mandrels*), tools and axis checklists, preset, run count + estimate, Run / Cancel with progress, sortable results table, double-click → `open_run(row)` (opens that run's project), *Export CSV...*.
- [ ] **Step 1: Test** (gui): fake runner rows fill the table; sorting by a column keeps row → run mapping; `open_run` opens the run folder; export writes the CSV.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass; run the full mandrel study (4 mandrels × 2 tools × rail / gantry) with `scripts/run_study.py`, record `bench/study_mandrels.csv`; screenshot. **Step 5: Commit** `v2 app: multi-run studies`; update `docs/STATUS.md`.
