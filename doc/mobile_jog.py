"""Jogging a mobile base (GitHub #4): it drives anywhere on the floor, so x and y have no limits
(the heading wraps; a lift keeps its travel), and a drive step is given in the base's own frame
(forward = the base's front, left = its left side) or in the world's (forward = +x, left = +y)."""

from __future__ import annotations

import math

FREE = ("x", "y")


def wrap(a: float) -> float:
    return (float(a) + math.pi) % (2 * math.pi) - math.pi


def free_clip(c, v: dict) -> dict:
    """``c.clip(v)``, but a mobile base keeps its x / y as given and its heading wrapped."""
    out = c.clip(v)
    if getattr(c, "kind", None) == "mobile":
        for n in FREE:
            if n in v and n in out:
                out[n] = float(v[n])
        if "yaw" in v and "yaw" in out:
            out["yaw"] = wrap(v["yaw"])
    return out


def step(v: dict, forward: float, left: float, turn: float, frame: str = "base") -> dict:
    """``v`` moved ``forward`` / ``left`` (m) and turned ``turn`` (rad, counter-clockwise)."""
    yaw = float(v.get("yaw", 0.0))
    if frame == "base":
        c, s = math.cos(yaw), math.sin(yaw)
        dx, dy = c * forward - s * left, s * forward + c * left
    else:
        dx, dy = forward, left
    return {**v, "x": float(v["x"]) + dx, "y": float(v["y"]) + dy, "yaw": wrap(yaw + turn)}
