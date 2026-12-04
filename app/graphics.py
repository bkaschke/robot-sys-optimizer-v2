"""Graphics settings (design 6.4): a preset and the switches behind it, saved per user (QSettings),
not per project. *Performance* suits an older GPU (the user's RX 480 on large mandrels)."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from PySide6.QtCore import QSettings


@dataclass(frozen=True)
class GraphicsSettings:
    aa: str = "fxaa"  # "none" | "fxaa" | "msaa"
    ssao: bool = False  # ambient occlusion
    shadows: bool = False
    edges: bool = True  # feature edges on parts
    lod_while_moving: bool = True  # simplified display while the view moves
    transparency: bool = False  # depth peeling: correct overlap of transparent items (slower)
    simple_cube: bool = False  # view cube without the hover highlight (GitHub #2: older cards)


PRESETS: dict[str, GraphicsSettings] = {
    "Performance": GraphicsSettings(aa="none", ssao=False, shadows=False, edges=False, lod_while_moving=True),
    "Balanced": GraphicsSettings(aa="fxaa", ssao=False, shadows=False, edges=True, lod_while_moving=True),
    "Quality": GraphicsSettings(
        aa="msaa", ssao=True, shadows=False, edges=True, lod_while_moving=False, transparency=True
    ),
}
DEFAULT = "Balanced"


def store() -> QSettings:
    """The per-user settings. Uses ``QSettings.defaultFormat()`` (the registry on Windows; the
    tests switch it to an ini file in their temporary folder)."""
    return QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope, "rso", "rso2")


def load_settings() -> tuple[str, GraphicsSettings]:
    """(preset name or "Custom", settings) last saved by this user."""
    s = store()
    name = str(s.value("graphics/preset", DEFAULT))
    if name in PRESETS:
        return name, PRESETS[name]
    fields = asdict(PRESETS[DEFAULT])
    for k, v in fields.items():
        raw = s.value(f"graphics/{k}", v)
        fields[k] = raw if isinstance(v, str) else str(raw).lower() in ("true", "1")
    return "Custom", GraphicsSettings(**fields)


TARGET_KEY = "view/target_scale"


def load_target_scale() -> float:
    """Target marker size factor last saved by this user (1 = the default size)."""
    try:
        return max(0.1, min(10.0, float(store().value(TARGET_KEY, 1.0))))
    except (TypeError, ValueError):
        return 1.0


def save_target_scale(scale: float) -> None:
    s = store()
    s.setValue(TARGET_KEY, float(scale))
    s.sync()


def save_settings(name: str, gs: GraphicsSettings) -> None:
    s = store()
    s.setValue("graphics/preset", name)
    for k, v in asdict(gs).items():
        s.setValue(f"graphics/{k}", v)
