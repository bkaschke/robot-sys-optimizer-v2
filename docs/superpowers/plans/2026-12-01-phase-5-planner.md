# Phase 5: The One Planner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One planner for every robot system (design 6.8a): presets *Quick*, *Thorough*, *Rules only*, *Check only*; fixed-for-the-job DOFs (mount / pedestal / gantry Z) searched in their range; differential drive costs its turns; edge points checked on request; results shown with stations coloured so no two neighbours look alike.

**Architecture:** v1's planner body lived in its GUI (`ui/plan_job.py`, `ui/stations.py`, `ui/rules_ui.py`, `ui/session.py` helpers). `doc/plan.py` is that body, headless, reading a `Document`: targets in the world frame, part footprint, carrier sites, the exact checker (`opt.parallel.CheckerSpec`), the reachability map, then `opt.placement.plan_stations` (or `opt.rules_plan.plan_rules`). Fixed DOFs are an outer search around it (`doc/plan_fixed.py`). `app/plan_panel.py` runs it in a worker thread and adds the plans as studies.

**Tech Stack:** v1 `opt.placement`, `opt.reachability`, `opt.sites`, `opt.contour`, `opt.parallel`, `opt.rules_plan`, `core.edge_check`; PySide6 (`QThread`).

**Spec:** `docs/superpowers/specs/2026-12-01-qt-v2-design.md` (6.8a, phase 5 row of section 10). Baseline: `bench/baseline_v1.csv`.

## Global Constraints

- `core/`, `opt/`, `doc/` never import Qt; the planner runs without the GUI.
- v1 defaults: candidate grid 100 mm, refinement `cmaes`, zones on, connected station areas on, max stations from `optimizer.max_stations` (static base: 1), cost weights from `optimizer.weights`.
- Plans of the v1 examples match v1 (`bench/baseline_v1.csv`): same number of plans, best cost within 2 %.
- A result records the inputs it was made from (`Document.record_study`).
- The C++ kernel (`kernel/`) cannot be built on this PC (no MSVC): kernel #1 stays a Python reference with a ledgered ruling.
- Commits local, no `Co-Authored-By` trailer.

## Review Focus

1. **Missing inputs**: no robot, tool, part or targets, or a robot without analytic IK, gives one readable reason and no plan.
2. **Cancel**: cancelling mid-run returns the plans found so far (or none) and leaves the document unchanged until the user applies a plan.
3. **Z search bounds**: a Z range of one value plans once; the chosen Z is always inside the range.
4. **Colouring**: two stops whose point areas touch never get the same colour, for any number of stops.
5. **Differential drive**: travel between two stops is never shorter than the omnidirectional straight line.

---

### Task 1: Headless planner

**Files:**
- Create: `doc/plan.py`, `tests/test_plan.py`, `scripts/bench_plan.py`

**Interfaces:**
- Produces:
  - `doc.plan.PRESETS = ("quick", "thorough", "rules", "check")` + `LABELS`.
  - `PlanRequest` (dataclass): `preset="thorough"`, `max_stations: int | None = None` (None: `optimizer.max_stations`), `step_mm=100.0`, `zoning=True`, `areas=True`, `refine="cmaes"`, `rules_objective="Fewest stations"`, `sing_pct=5.0`, `workers=1`.
  - `PlanOutcome` (dataclass): `plans: list[tuple[Solution, dict]]`, `status: str`, `seconds: float`.
  - `why_not(doc) -> str | None` (first missing input, readable).
  - `world_targets(doc) -> opt.placement.Targets`, `part_footprint(doc) -> np.ndarray`, `sites(doc)`, `build_checker(doc, robot, sites, workers=1)`.
  - `plan(doc, req, progress=None, cancelled=None, on_solution=None) -> PlanOutcome` (raises `ValueError(why_not)`).
- [ ] **Step 1: Write `tests/test_plan.py`**: `why_not` of a new document names the robot; quick plan of `rail_long_part` gives ≥ 1 plan, every point id of the targets either assigned or unreached, stations inside the rail travel; `check` preset gives one plan whose single station is the current base; a cancelled run (cancelled always True) returns no plans and leaves `doc.project` unchanged; `@pytest.mark.slow`: thorough plan of `rail_long_part` and `mobile_amr` give the v1 number of plans and best cost within 2 % of `bench/baseline_v1.csv`.
- [ ] **Step 2: Run** → fail. **Step 3: Implement** (port of `ui/plan_job.station_job`, `ui/stations.start` settings, `ui/rules_ui.run`). **Step 4: Run** → pass.
- [ ] **Step 5: `scripts/bench_plan.py [--all] [--record]`** (each example in a fresh process; appends `bench/v2.csv` like the baseline).
- [ ] **Step 6: Commit** `v2 doc: headless planner (quick / thorough / rules / check)`.

### Task 2: Fixed DOFs and differential drive

**Files:**
- Create: `doc/plan_fixed.py`, `tests/test_plan_fixed.py`
- Modify: `doc/system.py` (`apply_z`), `doc/document.py` (`carrier()` honours the drive)

**Interfaces:**
- Produces:
  - `doc.system.apply_z(base, robot, settings, z) -> tuple[Base, Robot]` (pedestal / static: robot base z and the pedestal height; carriers: `T_mount` z, robot re-seated on the carriage).
  - `doc.plan_fixed.z_values(settings, n=5) -> list[float]` (one value when the range is one value or None).
  - `doc.plan_fixed.plan_with_z(doc, req, n=5, progress, cancelled) -> PlanOutcome`: quick plan per Z level on a copy of the document, then `req` at the best Z; each plan's `provenance["mount z"]`.
  - `doc.system.DiffDriveCarrier(Carrier)`: `travel(a, b)` = turn to the heading of the straight line + drive + turn to b's heading, turns counted as `TURN_M_PER_RAD = 0.3` m of travel per rad; `Document.carrier()` returns it for mobile systems with `drive == "diff"`.
- [ ] **Step 1: Write `tests/test_plan_fixed.py`**: `z_values` of (0.5, 0.9) → 5 values from 0.5 to 0.9; of None → [current]; `apply_z` pedestal moves the robot base z; diff travel ≥ omni travel for random stop pairs (100, seed 0) and equals it for two stops on a line along the heading; `plan_with_z` on the rail example with `z_range=(0.5, 1.1)` and the quick preset returns a plan whose `mount z` is in the range and whose cost is ≤ the quick plan's cost at each end of the range.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass.
- [ ] **Step 5: Commit** `v2 doc: fixed-for-the-job Z search, differential drive travel`.

### Task 3: Plan panel, results and station colours

**Files:**
- Create: `app/plan_panel.py`, `doc/colors.py`, `tests/test_plan_panel.py`, `tests/test_colors.py`
- Modify: `app/main_window.py` (Plan dock), `app/viewport.py` (targets coloured by station of the shown plan), `doc/document.py` (`add_study(sol, results)` undoable via the `results` item)

**Interfaces:**
- Produces:
  - `doc.colors.PALETTE` (8 colours), `station_colors(sol, P_by_id: dict[int, np.ndarray], spacing: float) -> list[str]` (greedy graph colouring; stops are neighbours when a point of one lies within `1.5 * spacing` of a point of the other).
  - `PlanPanel(window)`: preset combo, max stations, *Check edge points* checkbox, *Plan* / *Cancel*, progress bar, results list (label, stations, cost, reached); `run(block=False)`; `show_plan(i)` colours the targets by station.
  - Item `"results"` in `doc.document.FIELDS` (Project.results); a finished run is one `SetItem("results")` and `record_study` per plan.
- [ ] **Step 1: Write tests**: `test_colors.py`: a chain of 5 stops (neighbours i, i+1) never shares a colour with a neighbour; 9 mutually touching stops still get 9 entries (palette cycles, a ruling); `test_plan_panel.py` (gui): rail example, preset quick, `run(block=True)` → results list has ≥ 1 row, `doc.get("results")` has the plans, `show_plan(0)` makes the viewport draw targets with ≥ 1 colour per stop and neighbouring stops differ; one undo removes the plans; *Check edge points* on adds an `edge` note to the plan's breakdown (`breakdown["edge gaps"]`).
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass; screenshot of the rail example with coloured stations.
- [ ] **Step 5: Commit** `v2 app: plan panel, results, station colours`; update `docs/STATUS.md` with the benchmark rows (`scripts/bench_plan.py --all --record`).
