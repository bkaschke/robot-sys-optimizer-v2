"""The Builder (design phase 9, section 8 *Package builder: merge*): v1's package builder editing
logic (``ui/package_builder``, ``ui/package_presets``) without the GUI. A ``core.urdf_package
.Package`` (tool, part, rail, gantry or mobile robot) is edited by named steps, written as a URDF
package (``write_package``: URDF, package.yaml, meshes) and turned into project items."""

from __future__ import annotations

import shutil
from pathlib import Path

from core.schema import Pose
from core.urdf_package import (
    STAGES,
    Frame,
    Package,
    Part,
    check,
    collision_files,
    safe,
    to_base,
    to_tool,
    write_package,
)

KINDS = tuple(STAGES)  # tool, part, rail, gantry, mobile
LABELS = {
    "tool": "End effector",
    "part": "Part",
    "rail": "Rail",
    "gantry": "Gantry",
    "mobile": "Mobile robot",
}
CHASSIS = (1.0, 0.7, 0.35)  # m, L x W x H (v1 ui.package_presets)
MAST = (0.18, 0.18)
PLATE = (0.4, 0.4, 0.04)


class Builder:
    def __init__(self, kind: str = "tool", name: str = "my_tool"):
        self.pkg = Package(kind="tool", name=name, tcps=[Frame(name="tcp")])
        self.mesh_dir: Path | None = None  # where mesh parts' files are (imported meshes)
        if kind != "tool":
            self.set_kind(kind)

    def _update(self, **kw) -> None:
        self.pkg = self.pkg.model_copy(update=kw)

    def default_stage(self) -> str:
        return {"tool": "tool", "part": "part", "mobile": "chassis"}.get(self.pkg.kind, "carriage")

    def set_kind(self, kind: str) -> None:
        """v1 ``_set_kind``: parts kept, their stages remapped; a tool keeps / gets a TCP, rails and
        gantries get default travel."""
        if kind not in STAGES:
            raise ValueError(f"unknown package kind {kind!r}; one of {', '.join(STAGES)}")
        ok = STAGES[kind]
        remap = {"fixed": "chassis", "chassis": "fixed", "bridge": "carriage"}
        parts = []
        for x in self.pkg.parts:
            st = (
                x.stage
                if x.stage in ok
                else remap.get(x.stage, ok[min(1, len(ok) - 1)] if kind not in ("tool", "part") else kind)
            )
            parts.append(x.model_copy(update={"stage": st if st in ok else ok[0]}))
        tcps = self.pkg.tcps or ([Frame(name="tcp")] if kind == "tool" else [])
        travel = {"x": self.pkg.x or (-1.5, 1.5)} if kind in ("rail", "gantry") else {"x": None}
        travel["y"] = (self.pkg.y or (-1.0, 1.0)) if kind == "gantry" else None
        self._update(kind=kind, parts=parts, tcps=tcps, **travel)

    def rename(self, name: str) -> None:
        self._update(name=name)

    def add(self, part: Part) -> Part:
        """v1 ``_add``: a name already used gets ``_2``, ``_3``..."""
        names = {x.name for x in self.pkg.parts}
        base, k = part.name, 2
        while part.name in names:
            part = part.model_copy(update={"name": f"{base}_{k}"})
            k += 1
        self._update(parts=[*self.pkg.parts, part])
        return part

    def set_part(self, i: int, part: Part) -> None:
        parts = list(self.pkg.parts)
        parts[i] = part
        self._update(parts=parts)

    def remove(self, i: int) -> None:
        parts = list(self.pkg.parts)
        del parts[i]
        self._update(parts=parts)

    def set_tcps(self, frames: list[Frame]) -> None:
        self._update(tcps=list(frames))

    def set_mount(self, pose: Pose) -> None:
        self._update(mount=pose)

    def set_travel(self, x=None, y=None, lift=None) -> None:
        kw = {}
        if x is not None:
            kw["x"] = tuple(float(v) for v in x)
        if y is not None:
            kw["y"] = tuple(float(v) for v in y)
        if lift is not None:
            kw["lift"] = tuple(float(v) for v in lift) if tuple(lift) != (0.0, 0.0) else None
        self._update(**kw)

    # --- mobile presets (v1 ui.package_presets) -------------------------------------------------

    def add_mobile_base(self, size=CHASSIS) -> Part:
        return self.add(
            Part(name="chassis", stage="chassis", shape="box", size=tuple(float(v) for v in size))
        )

    def chassis_top(self) -> float:
        top = 0.0
        for x in self.pkg.parts:
            if x.stage != "chassis" or x.shape == "mesh":
                continue
            h = x.size[2] if x.shape == "box" else x.height
            top = max(top, float(x.pose.xyz[2]) + float(h))
        return top

    def add_vertical_stage(self, mast_height: float = 1.2, travel: float = 0.8) -> tuple[Part, Part]:
        if self.pkg.kind != "mobile":
            raise ValueError("a vertical stage is for a mobile robot package")
        if travel <= 0 or mast_height <= 0:
            raise ValueError("the mast height and the lift travel must be greater than 0")
        if not any(x.stage == "chassis" for x in self.pkg.parts):
            self.add_mobile_base()
        z0 = self.chassis_top()
        x0 = -0.25 * CHASSIS[0]
        mast = self.add(
            Part(
                name="mast",
                stage="chassis",
                shape="box",
                size=(MAST[0], MAST[1], float(mast_height)),
                pose=Pose(xyz=(x0, 0.0, z0)),
            )
        )
        plate_z = z0 + max(0.0, float(mast_height) - float(travel) - PLATE[2])
        plate = self.add(
            Part(
                name="lift_plate",
                stage="lift",
                shape="box",
                size=PLATE,
                pose=Pose(xyz=(x0 + 0.5 * (MAST[0] + PLATE[0]), 0.0, plate_z)),
            )
        )
        self._update(lift=(0.0, float(travel)), mount=Pose(xyz=(plate.pose.xyz[0], 0.0, plate_z + PLATE[2])))
        return mast, plate

    # --- output ---------------------------------------------------------------------------------

    def check(self) -> list[str]:
        return check(self.pkg)

    # --- phase 14: contacts, STEP coordinate systems, open --------------------------------------

    def set_contacts(self, i: int, parts: list[str]) -> None:
        """The parts of TCP ``i`` that touch the work (contact checks skip them)."""
        names = {x.name for x in self.pkg.parts}
        tcps = list(self.pkg.tcps)
        keep = [n for n in parts if n in names]
        faces = {k: v for k, v in tcps[i].contact_faces.items() if k in keep}
        tcps[i] = tcps[i].model_copy(update={"contact_parts": keep, "contact_faces": faces})
        self.set_tcps(tcps)

    def set_datums(self, i: int, datums: dict[str, Pose]) -> None:
        """STEP coordinate systems of part ``i`` (part frame)."""
        self.set_part(i, self.pkg.parts[i].model_copy(update={"datums": dict(datums)}))

    def datum_names(self) -> list[str]:
        """'part: datum' for every coordinate system of every part."""
        return [f"{x.name}: {d}" for x in self.pkg.parts for d in x.datums]

    def tcp_from_datum(self, label: str, name: str | None = None) -> Frame:
        """A new TCP at the coordinate system ``label`` ('part: datum'), in the package frame."""
        from core.transforms import matrix_to_pose, pose_to_matrix

        part, _, d = label.partition(": ")
        x = next((x for x in self.pkg.parts if x.name == part and d in x.datums), None)
        if x is None:
            raise ValueError(f"no coordinate system {label!r}")
        T = pose_to_matrix(x.pose) @ pose_to_matrix(x.datums[d])
        taken = {t.name for t in self.pkg.tcps}
        name = name or d
        k = 2
        base = name
        while name in taken:
            name, k = f"{base}_{k}", k + 1
        f = Frame(name=name[:64], pose=matrix_to_pose(T))
        self.set_tcps([*self.pkg.tcps, f])
        return f

    def open(self, folder: Path, work: Path) -> Path:
        """Load a saved package folder (its package.yaml as authored: contacts, collision,
        coordinate systems); its meshes are copied under ``work``. Returns the URDF."""
        from core.urdf_package import open_package, zip_folder

        folder = Path(folder)
        if not folder.is_dir():
            raise ValueError(f"not a folder: {folder}")
        dest = Path(work) / "opened" / safe(folder.name)
        pkg, urdf = open_package(zip_folder(folder), dest)
        self.pkg = pkg
        self.mesh_dir = urdf.parent / "meshes"
        return urdf

    def write(self, dest: Path, mesh_dir: Path | None = None) -> Path:
        """The package folder (replaced); returns the URDF."""
        dest = Path(dest)
        mesh_dir = mesh_dir or self.mesh_dir
        if mesh_dir is not None and dest.exists() and Path(mesh_dir).resolve().is_relative_to(dest.resolve()):
            raise ValueError("the meshes are inside the folder being replaced")
        if dest.exists():
            shutil.rmtree(dest)
        return write_package(self.pkg, mesh_dir, dest)

    def use(self, doc, dest: Path) -> dict:
        """Write the package to ``dest`` and return the project items it sets (one undo step for
        the caller): a tool -> ``{"tool"}``; a rail, gantry or mobile robot -> ``{"axis", "system",
        ["robot"]}``. A part package is used through doc.files.import_part."""
        from core.transforms import matrix_to_pose
        from doc.system import SystemSettings, base_pose_on

        problems = self.check()
        if problems:
            raise ValueError("; ".join(problems))
        urdf = self.write(dest)
        dest = Path(dest)
        folder = doc.folder
        rel = (lambda p: p.relative_to(folder).as_posix()) if folder and dest.is_relative_to(folder) else str
        if self.pkg.kind == "tool":
            return {"tool": to_tool(self.pkg, rel(urdf))}
        if self.pkg.kind == "part":
            raise ValueError("use a part package with Import part")
        base = to_base(self.pkg, rel(dest / "meshes"), doc.get("axis"), collision_files(self.pkg, dest))
        old = doc.get("system")
        values = {"axis": base, "system": SystemSettings(kind=self.pkg.kind, drive=old.drive, lift=old.lift)}
        robot = doc.get("robot")
        if robot is not None:  # the robot onto the new carriage, the axes mid-travel
            values["robot"] = robot.model_copy(update={"base_pose": matrix_to_pose(base_pose_on(base))})
        return values
