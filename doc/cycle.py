"""The project's cycle speeds (phase 13): ``doc.extras.CycleSpeeds`` as core's CycleSettings."""

from __future__ import annotations

import dataclasses


def cycle_settings(doc):
    """core.cycle_time.CycleSettings with the project's speeds (defaults when none are saved)."""
    from core.cycle_time import CycleSettings

    v = doc.get("cycle").model_dump()
    names = {f.name for f in dataclasses.fields(CycleSettings)}
    return CycleSettings(**{k: x for k, x in v.items() if k in names})
