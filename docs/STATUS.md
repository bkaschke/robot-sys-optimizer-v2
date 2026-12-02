# v2 status

Phases from the design (section 10). Updated at the end of every task.

| Phase | State | Notes |
|---|---|---|
| 0 Foundation (repo, env, kernel spike, baselines, mandrels) | done except the kernel build | env rso2; baselines `bench/baseline_v1.csv`; mandrels `assets/parts/mandrels` (STEP mm + STL m, 40k-145k triangles). **Blocked:** `rso_kernel` sources are in `kernel/` but this PC has no C++ compiler (VS 2022 has no *Desktop development with C++* workload, no Windows 10 SDK); install that workload, then `pip install --no-build-isolation -e kernel` with the rso2 env on PATH; `tests/test_kernel.py` then runs instead of skipping |
| 1 core/ + opt/ carried over | done | 150 v1 tests pass in v2; approach cones and the v1 batch CLI test dropped |
| 2 Document, undo, tree, viewport, workspaces | done | `run.bat` / `python -m app [folder]`: opens v1 examples (read-only: Save makes a copy) and v2 projects; model tree with show/hide and out-of-date studies; part / robot base position editable with undo; graphics presets; view cube. Workspace toolbars hold only the view actions so far |
| 3 Part and targets | done | File ▸ Import part (STEP keeps CAD faces; STL units guessed); mouse tools Face / Brush ± / Fill ± / Add / Delete points on the Quote and Layout toolbars; Targets panel: groups keep their generator (grid / projected / even / raster) and re-run when a setting changes, hand edits kept; per-group path pattern and path preview |
| 4 Robot, tool, external axis | done | Setup panel: robot (registry), mount (floor / wall / ceiling / angled / pedestal), system (static, pedestal, rail, floor X-Y, gantry, mobile, mobile + lift) as a DOF table with ranges and when each may change, drive (omni / differential); tool from the library or a STEP / STL import snapped to the flange by a STEP datum (TCP on a datum too); stay-out boxes. Jog panel: joints, TCP in world / base / tool frame, external-axis sliders, Home / Set as home |
| 5 The one planner, kernel #1 | not started | |
| 6 Quote workspace, PDF report | not started | |
| 7 Paths & Programs, cycle time | not started | |
| 8 Tool changer, controller feedback, fiducials | not started | |
| 9 Builder, multi-run studies | not started | |
| 10 Polish, portable zip | not started | |
