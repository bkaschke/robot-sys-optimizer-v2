"""The project document (design 6.2): model items, their hashes and the study dependency graph.

v1 kept the project in a GUI ``Session`` with setup fingerprints, per-tab *Confirm* steps and a lock
for Viser's callback threads. v2 keeps one ``core.schema.Project`` here, edited only through ``set``
(called by undoable commands, ``doc.commands``) on the GUI thread:

- **Items** are the project's sections: part, targets, robot, tool, external axis, stay-out zones and
  optimizer settings. Each has a hash of its saved form.
- **Studies** (the plans in ``project.results``) remember the hashes of the items they were made
  from (``record_study``). ``out_of_date`` lists the items changed since: the tree shows a "needs
  re-run" mark, nothing is blocked (no confirm steps). Undoing an edit brings the hash back, so the
  study is current again. A plan opened from a v1 project has no record: ``["v1"]``.
- **Models** of the items (Pinocchio robot, part mesh, tool model, carrier) are cached by item hash.

No Qt here (tests/test_layers.py): the planner, batch runs and a headless CLI use the same document.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path

import numpy as np
import trimesh

from core import schema
from core.transforms import pose_to_matrix

REPO = Path(__file__).resolve().parents[1]
MESH_EXTS = (".stl", ".obj", ".ply")
STEP_EXTS = (".step", ".stp")
PART_EXTS = MESH_EXTS + STEP_EXTS
UNIT_SCALE = {"m": 1.0, "mm": 1e-3, "in": 0.0254}

# item -> Project field
FIELDS = {
    "part": "part",
    "targets": "targets",
    "robot": "robot",
    "tool": "end_effector",
    "axis": "base",
    "stayouts": "stayouts",
    "optimizer": "optimizer",
    "results": "results",  # plans (studies); not an input of other studies
}
ITEMS: tuple[str, ...] = tuple(FIELDS)
STUDY_INPUTS: tuple[str, ...] = (
    *(i for i in ITEMS if i != "results"),
    "system",
    "changer",
    "feedback",
    "joint_pref",
)  # a study depends on every item (finer dependencies later)


def _dump(value) -> object:
    if value is None:
        return None
    if isinstance(value, list):
        return [_dump(v) for v in value]
    return value.model_dump(mode="json")


def load_mesh(path: Path, units: str = "m") -> trimesh.Trimesh:
    """A triangle mesh in metres (STL / OBJ / PLY)."""
    if path.suffix.lower() not in MESH_EXTS:
        raise ValueError(f"unsupported mesh type {path.suffix}; use {', '.join(MESH_EXTS)}")
    mesh = trimesh.load(path, force="mesh")
    if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
        raise ValueError(f"{path.name} contains no triangles")
    mesh.apply_scale(UNIT_SCALE[units])
    return mesh


class Document:
    def __init__(
        self,
        project: schema.Project,
        folder: Path | None = None,
        study_inputs: dict[str, dict[str, str]] | None = None,
        features: dict | None = None,
        system=None,
        extras: dict | None = None,
    ):
        self.project = project
        self.folder = Path(folder) if folder is not None else None
        self.study_inputs: dict[str, dict[str, str]] = dict(study_inputs or {})
        self._features: dict = {}
        if features:
            self._features = self._check_features(features)
        self._system = None if system is None else self._check_system(system)
        self._extras = {k: self._check_extra(k, v) for k, v in (extras or {}).items()}
        self.revision = 0
        self.listeners: list[Callable[[str], None]] = []
        self.note = ""  # a message for the user from the last edit (doc.commands: plans cleared)
        self._cache: dict[str, tuple[str, object]] = {}

    # --- items ------------------------------------------------------------------------------

    def joint_pref_settings(self) -> tuple[tuple[str, str, str], ...]:
        """The project's arm configuration preference as ``CheckSettings.config_pref``."""
        return self.get("joint_pref").settings()

    def get(self, item: str):
        if item == "features":
            return dict(self._features)
        if item in _extras():
            return self._extras.get(item) or _extras()[item]()
        if item == "system":
            from doc.system import infer_settings

            return self._system if self._system is not None else infer_settings(self.project.base)
        return getattr(self.project, FIELDS[item])

    def set(self, item: str, value) -> None:
        """Replace an item. The whole project is validated with the new value first: an invalid one
        raises ``ValueError`` (pydantic's ValidationError) and changes nothing. ``"features"`` (the
        target groups' generators, ``doc.targets``) is kept beside the project, not in it."""
        if item == "features":
            self._features = self._check_features(value)
        elif item == "system":
            self._system = self._check_system(value)
        elif item in _extras():
            self._extras[item] = self._check_extra(item, value)
        else:
            data = self.project.model_dump(mode="json")
            data[FIELDS[item]] = _dump(value)
            self.project = schema.Project.model_validate(data)  # raises before anything changes
        self.revision += 1
        for fn in list(self.listeners):
            fn(item)

    def take_note(self) -> str:
        n, self.note = self.note, ""
        return n

    def validate(self, values: dict) -> None:
        """Raise ``ValueError`` if setting these items (item -> value) would be refused; changes
        nothing (lets the GUI refuse an edit before it goes on the undo stack)."""
        data = self.project.model_dump(mode="json")
        for item, value in values.items():
            if item == "features":
                self._check_features(value)
            elif item == "system":
                self._check_system(value)
            elif item in _extras():
                self._check_extra(item, value)
            else:
                data[FIELDS[item]] = _dump(value)
        schema.Project.model_validate(data)

    @staticmethod
    def _check_features(value) -> dict:
        from doc.targets import GroupFeature

        return {str(k): GroupFeature.model_validate(v) for k, v in dict(value).items()}

    @staticmethod
    def _check_extra(item: str, value):
        cls = _extras()[item]
        return cls.model_validate(value.model_dump() if hasattr(value, "model_dump") else value)

    @staticmethod
    def _check_system(value):
        from doc.system import SystemSettings

        return SystemSettings.model_validate(
            value if not hasattr(value, "model_dump") else value.model_dump()
        )

    @property
    def frozen_groups(self) -> list[str]:
        """Target groups without a generator: their points are kept as they are (v1, CSV)."""
        return [g.name for g in self.project.targets.groups if g.name not in self._features]

    def item_hash(self, item: str) -> str:
        value = self.get(item)
        if item == "features":
            value = {k: v.model_dump(mode="json") for k, v in value.items()}
        elif item == "system" or item in _extras():
            value = value.model_dump(mode="json")
        else:
            value = _dump(value)
        text = json.dumps(value, sort_keys=True, separators=(",", ":"))
        return hashlib.sha1(text.encode("utf-8")).hexdigest()

    # --- studies ----------------------------------------------------------------------------

    def studies(self) -> list[schema.Solution]:
        return self.project.results

    @staticmethod
    def study_key(sol: schema.Solution) -> str:
        return sol.key

    def record_study(self, sol: schema.Solution) -> None:
        """Remember the inputs ``sol`` was made from (call when a study's result arrives)."""
        self.study_inputs[sol.key] = {i: self.input_hash(i) for i in STUDY_INPUTS}

    def out_of_date(self, key: str) -> list[str]:
        """Items changed since the study was made; ``["v1"]`` when it has no record."""
        rec = self.study_inputs.get(key)
        if rec is None:
            return ["v1"]
        return [
            i
            for i in STUDY_INPUTS
            if rec.get(i, _default_hash(i)) not in (self.input_hash(i), self.item_hash(i))
        ]

    def input_hash(self, item: str) -> str:
        """``item_hash`` of what a plan depends on: the robot without its home (GitHub #15: only the
        paths use it). A record made with the full hash still matches while nothing changed."""
        if item == "robot" and self.project.robot is not None:
            r = self.project.robot
            text = json.dumps(
                _dump(r.model_copy(update={"home_deg": None})), sort_keys=True, separators=(",", ":")
            )
            return hashlib.sha1(text.encode()).hexdigest()
        return self.item_hash(item)

    # --- files ------------------------------------------------------------------------------

    def resolve(self, rel: str) -> Path:
        """Absolute path of an asset: as given if absolute, else in the project folder, else in
        the repo (shipped robots, tools, parts)."""
        p = Path(rel)
        if p.is_absolute():
            if p.exists():
                return p
            raise FileNotFoundError(f"file not found: {rel}")
        for base in (self.folder, REPO):
            if base is not None and (base / p).exists():
                return (base / p).resolve()
        raise FileNotFoundError(f"file not found in the project or the program folder: {rel}")

    # --- models of the items (cached by item hash) ------------------------------------------

    def _cached(self, name: str, item: str, make: Callable[[], object]):
        h = self.item_hash(item)
        hit = self._cache.get(name)
        if hit is not None and hit[0] == h:
            return hit[1]
        value = make()
        self._cache[name] = (h, value)
        return value

    def T_world_part(self) -> np.ndarray:
        part = self.project.part
        return pose_to_matrix(part.pose) if part is not None else np.eye(4)

    def T_world_base(self) -> np.ndarray:
        r = self.project.robot
        return pose_to_matrix(r.base_pose) if r is not None else np.eye(4)

    def _part_geometry(self):
        """(mesh in the part frame, B-rep face per triangle or None), cached by the part item."""
        part = self.project.part
        if part is None:
            raise ValueError("no part loaded")

        def make():
            path = self.resolve(part.mesh)
            if path.suffix.lower() in STEP_EXTS:  # B-rep faces kept (design 6.5); always mm
                from core.step_faces import load_step

                sm = load_step(path)
                if part.scale != 1.0:
                    sm.mesh.apply_scale(part.scale)
                return sm.mesh, sm.face_of
            mesh = load_mesh(path, part.units)
            if part.scale != 1.0:
                mesh.apply_scale(part.scale)
            return mesh, None

        return self._cached("part_geometry", "part", make)

    def part_mesh(self) -> trimesh.Trimesh:
        return self._part_geometry()[0]

    def part_faces(self) -> np.ndarray | None:
        """B-rep face index per triangle of ``part_mesh`` (STEP parts), else None."""
        return self._part_geometry()[1]

    def robot_model(self):
        """``core.robot.Robot`` of the robot item (registry name or URDF; saved joint limits)."""
        pr = self.project.robot
        if pr is None:
            return None

        def make():
            from core.robot import Robot

            if pr.name is not None:
                robot = Robot.from_registry(pr.name)
            else:
                from core.urdf_import import inspect_urdf

                urdf = self.resolve(pr.urdf)
                info = inspect_urdf(urdf)
                robot = Robot.from_urdf(urdf, info.root_link, pr.flange_link or info.leaf_link, info.name)
            if pr.joint_limits_deg is not None:
                try:  # limits that do not fit this robot are dropped (as v1)
                    robot.set_limits(pr.joint_limits_deg)
                except ValueError:
                    pass
            return robot

        return self._cached("robot", "robot", make)

    def home_q(self) -> np.ndarray | None:
        """Home joints (rad): the project's saved home, else the robot's spec home."""
        r = self.robot_model()
        if r is None:
            return None
        h = self.project.robot.home_deg
        if h is not None and len(h) == r.nq:
            return np.clip(np.radians(np.asarray(h, float)), r.lower, r.upper)
        return r.home_q()

    def tool_model(self):
        ee = self.project.end_effector
        if ee is None:
            return None

        def make():
            from core.tool import ToolModel

            return ToolModel(ee, self.resolve(ee.urdf) if ee.urdf else None)

        return self._cached("tool", "tool", make)

    def carrier(self):
        """``core.carrier.Carrier`` of the external axis (mesh bodies resolved like other assets)."""
        from core.carrier import Carrier

        s = self.get("system")
        base = self._mobile_base()
        if s.drive == "diff" and base.carrier == "mobile":
            from doc.system import DiffDriveCarrier

            return DiffDriveCarrier(base, self.T_world_base(), resolve=self.resolve)
        return Carrier(base, self.T_world_base(), resolve=self.resolve)

    def _mobile_base(self):
        """The axis; a mobile base's travel widened to wherever the part is (GitHub #14)."""
        base = self.project.base
        if base.carrier != "mobile" or base.mode != "movable" or self.project.part is None:
            return base
        from doc.plan import part_footprint
        from doc.system import mobile_area

        r = self.project.robot
        spec = self.robot_model().spec if r is not None else None
        reach = float(getattr(spec, "reach_m", None) or 2.0)
        return mobile_area(base, part_footprint(self), reach)


def _extras() -> dict:
    from doc.extras import EXTRAS

    return EXTRAS


def _default_hash(item: str) -> str | None:
    """Hash of an extra item at its default (a study recorded before the item existed used it)."""
    if item not in _extras():
        return None
    text = json.dumps(_extras()[item]().model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(text.encode("utf-8")).hexdigest()
