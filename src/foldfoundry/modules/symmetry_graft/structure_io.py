"""Gemmi-backed PDB/mmCIF loading helpers."""

from importlib import import_module
from pathlib import Path
from typing import Any

from foldfoundry.errors import StructureError
from foldfoundry.modules.symmetry_graft.indexing import index_structure_atoms
from foldfoundry.modules.symmetry_graft.models import (
    AtomRecord,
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


def write_atom_records_mmcif(
    atoms: tuple[AtomRecord, ...],
    path: Path,
    *,
    coordinate_frame: CoordinateFrameMetadata,
    structure_name: str = "foldforge_assembly",
    force: bool = False,
) -> Path:
    """Write atom records as a minimal mmCIF coordinate file."""
    if not atoms:
        raise StructureError("cannot write mmCIF with no atoms")
    output_path = path.expanduser().resolve()
    if output_path.exists() and not force:
        raise StructureError(f"{output_path}: file exists; pass --force to overwrite")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    gemmi = require_gemmi()
    document = gemmi.cif.Document()
    block = document.add_new_block(_safe_cif_block_name(structure_name))
    block.set_pair("_entry.id", structure_name)
    _write_coordinate_frame_pairs(block, coordinate_frame)
    loop = block.init_loop(
        "_atom_site.",
        [
            "group_PDB",
            "id",
            "type_symbol",
            "label_atom_id",
            "label_alt_id",
            "label_comp_id",
            "label_asym_id",
            "label_entity_id",
            "label_seq_id",
            "pdbx_PDB_ins_code",
            "Cartn_x",
            "Cartn_y",
            "Cartn_z",
            "occupancy",
            "B_iso_or_equiv",
            "pdbx_formal_charge",
            "auth_seq_id",
            "auth_comp_id",
            "auth_asym_id",
            "auth_atom_id",
            "pdbx_PDB_model_num",
        ],
    )
    for atom_id, atom in enumerate(atoms, start=1):
        residue_number = "." if atom.residue_number is None else str(atom.residue_number)
        insertion_code = atom.insertion_code or "?"
        altloc = atom.altloc or "."
        element = atom.element or _element_from_atom_name(atom.atom_name)
        loop.add_row(
            [
                "ATOM",
                str(atom_id),
                element,
                atom.atom_name,
                altloc,
                atom.residue_name,
                atom.chain_id,
                "1",
                residue_number,
                insertion_code,
                f"{atom.x:.3f}",
                f"{atom.y:.3f}",
                f"{atom.z:.3f}",
                "1.00",
                "0.00",
                "?",
                residue_number,
                atom.residue_name,
                atom.chain_id,
                atom.atom_name,
                atom.model_id,
            ]
        )
    document.write_file(str(output_path))
    return output_path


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


def _write_coordinate_frame_pairs(block: Any, coordinate_frame: CoordinateFrameMetadata) -> None:
    cell = coordinate_frame.unit_cell
    if cell:
        block.set_pair("_cell.length_a", _format_float(cell.get("a")))
        block.set_pair("_cell.length_b", _format_float(cell.get("b")))
        block.set_pair("_cell.length_c", _format_float(cell.get("c")))
        block.set_pair("_cell.angle_alpha", _format_float(cell.get("alpha")))
        block.set_pair("_cell.angle_beta", _format_float(cell.get("beta")))
        block.set_pair("_cell.angle_gamma", _format_float(cell.get("gamma")))
    if coordinate_frame.space_group:
        block.set_pair(
            "_symmetry.space_group_name_H-M",
            _quote_cif_value(coordinate_frame.space_group),
        )


def _format_float(value: float | None) -> str:
    return "." if value is None else f"{value:.6g}"


def _safe_cif_block_name(value: str) -> str:
    safe = "".join(
        character if character.isalnum() or character in "_-" else "_" for character in value
    )
    return safe or "foldforge_assembly"


def _quote_cif_value(value: str) -> str:
    escaped = value.replace("'", "''")
    return f"'{escaped}'" if any(character.isspace() for character in escaped) else escaped


def _element_from_atom_name(atom_name: str) -> str:
    stripped = atom_name.strip()
    if not stripped:
        return "?"
    return stripped[0].upper()
