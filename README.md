# Robot System Optimizer v2

A desktop app (Qt) that designs a robot cell: where the robot and its external axis (rail, gantry,
mobile base, lift) stand, which end effector and robot fit, and proof that every target point is
reached without collision. Version 2 of `robot-sys-optimizer` (the Viser browser app), rebuilt for a
CAD-like feel, ease of use, speed and better graphics.

- Design: `docs/superpowers/specs/2026-12-01-qt-v2-design.md`
- Progress: `docs/STATUS.md`
- Developer guide: `CLAUDE.md`

Setup (Windows, Miniforge): `conda env create -f environment.yml`, then
`conda run -n rso2 python -m pip install --no-build-isolation -e kernel`.
