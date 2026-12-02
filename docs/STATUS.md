# v2 status

Phases from the design (section 10). Updated at the end of every task.

| Phase | State | Notes |
|---|---|---|
| 0 Foundation (repo, env, kernel spike, baselines, mandrels) | done except the kernel build | env rso2; baselines `bench/baseline_v1.csv`; mandrels `assets/parts/mandrels` (STEP mm + STL m, 40k-145k triangles). **Blocked:** `rso_kernel` sources are in `kernel/` but this PC has no C++ compiler (VS 2022 has no *Desktop development with C++* workload, no Windows 10 SDK); install that workload, then `pip install --no-build-isolation -e kernel` with the rso2 env on PATH; `tests/test_kernel.py` then runs instead of skipping |
| 1 core/ + opt/ carried over | done | 150 v1 tests pass in v2; approach cones and the v1 batch CLI test dropped |
| 2 Document, undo, tree, viewport, workspaces | done | `run.bat` / `python -m app [folder]`: opens v1 examples (read-only: Save makes a copy) and v2 projects; model tree with show/hide and out-of-date studies; part / robot base position editable with undo; graphics presets; view cube. Workspace toolbars hold only the view actions so far |
| 3 Part and targets | done | File ▸ Import part (STEP keeps CAD faces; STL units guessed); mouse tools Face / Brush ± / Fill ± / Add / Delete points on the Quote and Layout toolbars; Targets panel: groups keep their generator (grid / projected / even / raster) and re-run when a setting changes, hand edits kept; per-group path pattern and path preview |
| 4 Robot, tool, external axis | done | Setup panel: robot (registry), mount (floor / wall / ceiling / angled / pedestal), system (static, pedestal, rail, floor X-Y, gantry, mobile, mobile + lift) as a DOF table with ranges and when each may change, drive (omni / differential); tool from the library or a STEP / STL import snapped to the flange by a STEP datum (TCP on a datum too); stay-out boxes. Jog panel: joints, TCP in world / base / tool frame, external-axis sliders, Home / Set as home |
| 5 One planner | done (kernel blocked) | Plan panel: presets Quick / Thorough / Rules only / Check only, max stations, edge-point check; mount height searched in its Z range (fixed DOF); differential drive costs its turns; plans become the results (one undo step, recorded as up to date) and a plan is shown with stations coloured, neighbours never alike. Same plans and costs as v1, 22-33 % faster (bench/v2.csv: floor X-Y 24.0 s vs 34.3, gantry 105.5 vs 138.0, mobile 10.6 vs 13.6, mobile lift 167.3 vs 228.8, rail 5.5 vs 8.2). C++ kernel #1 not built: no MSVC C++ workload on this PC |
| 6 Quote + PDF | done | Quote workspace: five steps (Part, Surfaces with a process preset, Equipment, Run, Report), each ticked or saying what is missing; Make targets = grid at the process spacing + process tolerances (one undo step); Run is a quick plan; Export PDF writes report.html + report.pdf (Edge headless, offline) to the project's reports/ folder (asks for a folder for examples / unsaved projects). Report = v1's report with a summary and a 3D snapshot |
| 7 Paths & Programs, cycle time | not started | |
| 8 Tool changer, controller feedback, fiducials | not started | |
| 9 Builder, multi-run studies | not started | |
| 10 Polish, portable zip | not started | |
