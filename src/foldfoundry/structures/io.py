"""Gemmi-backed PDB/mmCIF loading helpers."""

from importlib import import_module
from pathlib import Path
from typing import Any

from foldfoundry.errors import StructureError
from foldfoundry.structures.indexing import index_structure_atoms
from foldfoundry.structures.models import (
    CoordinateFrameMetadata,
    StructureFormat,
    StructureHandle,
)


def detect_structure_format(path: Path) -> StructureFormat:
    """Detect a supported coordinate file format from the file suffix."""
    suffix = path.suffix.lower()
    if suffix in {".cif", ".mmcif"}:
        return "mmcif"
    if suffix in {".pdb", ".ent"}:
        return "pdb"
    raise StructureError(f"{path}: expected a PDB, .cif, or .mmcif structure file")


def load_structure(path: Path) -> StructureHandle:
    """Load a PDB/mmCIF structure with Gemmi and preserve source-frame metadata."""
    source_path = path.expanduser().resolve()
    if not source_path.exists():
        raise StructureError(f"{source_path}: file not found")
    if not source_path.is_file():
        raise StructureError(f"{source_path}: expected a structure file")

    structure_format = detect_structure_format(source_path)
    gemmi = require_gemmi()
    try:
        structure = gemmi.read_structure(str(source_path))
    except Exception as exc:  # pragma: no cover - Gemmi exception types are implementation details.
        raise StructureError(f"{source_path}: could not read structure: {exc}") from exc

    atoms = index_structure_atoms(structure)
    return StructureHandle(
        source_path=source_path,
        format=structure_format,
        structure=structure,
        structure_name=_structure_name(structure),
        coordinate_frame=_coordinate_frame_metadata(structure),
        atoms=atoms,
    )


def load_mmcif_block(path: Path) -> Any:
    """Load the sole mmCIF block for category-level metadata inspection."""
    gemmi = require_gemmi()
    try:
        document = gemmi.cif.read_file(str(path.expanduser().resolve()))
        return document.sole_block()
    except Exception as exc:  # pragma: no cover - Gemmi exception types are implementation details.
        raise StructureError(f"{path}: could not read mmCIF metadata: {exc}") from exc


def require_gemmi() -> Any:
    """Import Gemmi or raise a user-facing structure error."""
    try:
        return import_module("gemmi")
    except ImportError as exc:
        raise StructureError("Gemmi is required for structure inspection; install gemmi") from exc


def gemmi_version() -> str:
    """Return the active Gemmi version string."""
    gemmi = require_gemmi()
    return str(getattr(gemmi, "__version__", "unknown"))


def _structure_name(structure: Any) -> str | None:
    name = str(getattr(structure, "name", "") or "").strip()
    return name or None


def _coordinate_frame_metadata(structure: Any) -> CoordinateFrameMetadata:
    cell = getattr(structure, "cell", None)
    unit_cell: dict[str, float] = {}
    if cell is not None:
        maybe_cell = {
            "a": float(getattr(cell, "a", 0.0)),
            "b": float(getattr(cell, "b", 0.0)),
            "c": float(getattr(cell, "c", 0.0)),
            "alpha": float(getattr(cell, "alpha", 0.0)),
            "beta": float(getattr(cell, "beta", 0.0)),
            "gamma": float(getattr(cell, "gamma", 0.0)),
        }
        if any(value > 0.0 for value in maybe_cell.values()):
            unit_cell = maybe_cell

    space_group = str(getattr(structure, "spacegroup_hm", "") or "").strip() or None
    return CoordinateFrameMetadata(unit_cell=unit_cell, space_group=space_group)
