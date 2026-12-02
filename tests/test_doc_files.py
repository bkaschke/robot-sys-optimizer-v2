"""doc.files: open v1 and v2 project folders, save (and save as), clear errors."""

import json
import shutil
from pathlib import Path

import pytest

from core.schema import Solution, Station
from doc.files import ProjectError, open_project, save_project

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def test_open_v1_example():
    doc = open_project(EXAMPLES / "gantry_overhead")
    names = [g.name for g in doc.get("targets").groups]
    assert names and doc.frozen_groups == names
    doc.project.results.append(Solution(label="x", id="x", stations=[Station(xyz=(0, 0, 0))]))
    assert doc.out_of_date("x") == ["v1"]


def test_round_trip(tmp_path):
    doc = open_project(EXAMPLES / "rail_long_part")
    sol = Solution(label="p", id="p", stations=[Station(xyz=(1.0, 0, 0))])
    doc.project.results.append(sol)
    doc.record_study(sol)
    dest = tmp_path / "p"
    save_project(doc, dest)
    assert (dest / "project.json").exists() and (dest / "rso2.json").exists()
    assert doc.folder == dest
    back = open_project(dest)
    assert back.project.model_dump() == doc.project.model_dump()
    assert back.out_of_date("p") == []
    assert back.frozen_groups == doc.frozen_groups
    assert json.loads((dest / "rso2.json").read_text(encoding="utf-8"))["format"] == "rso2"


def _local_mesh_project(folder: Path) -> Path:
    """rail_long_part with its mesh copied into the project's own assets/."""
    folder.mkdir(parents=True)
    (folder / "assets").mkdir()
    shutil.copy(ROOT / "assets" / "parts" / "long_rail.stl", folder / "assets" / "part.stl")
    data = json.loads((EXAMPLES / "rail_long_part" / "project.json").read_text(encoding="utf-8"))
    data["part"]["mesh"] = "assets/part.stl"
    (folder / "project.json").write_text(json.dumps(data), encoding="utf-8")
    return folder


def test_save_as_copies_assets(tmp_path):
    src = _local_mesh_project(tmp_path / "a")
    doc = open_project(src)
    save_project(doc, tmp_path / "b")
    shutil.rmtree(src)  # the copy must not need the original
    back = open_project(tmp_path / "b")
    assert back.resolve("assets/part.stl").is_relative_to(tmp_path / "b")
    assert len(back.part_mesh().faces) > 0


def test_missing_mesh(tmp_path):
    src = _local_mesh_project(tmp_path / "a")
    (src / "assets" / "part.stl").unlink()
    with pytest.raises(ProjectError, match="part.stl"):
        open_project(src)


def test_not_a_project(tmp_path):
    with pytest.raises(ProjectError, match="project.json"):
        open_project(tmp_path)
