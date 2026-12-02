# Benchmarks

`baseline_v1.csv`: v1 at tag `v1-final` (6a3cfe1), `scripts/profile_plan.py --record --all` in the v1
repo (env `rso`, each example planned in a fresh process, no profiler), 2026-12-01 on the
development PC (Ryzen 7 1700X). Columns: seconds for one *Plan stations* run, number of plans,
best cost. v2's planner (phase 5) is judged against these: same results and cost, less time.
Note: a few short GUI tests ran on the same PC during the gantry and mobile_lift runs, so those two
may read slightly high (earlier v1 rows: 126.6 s and 191.5 s).
