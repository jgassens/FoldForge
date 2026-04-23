"""AlphaFold 3 export-only backend."""

import json
from pathlib import Path
from typing import Any

from foldfoundry.errors import ExportError
from foldfoundry.models import DnaEntity, FoldSpec, LigandEntity, ProteinEntity, RnaEntity

AF3_DIALECT = "alphafold3"
AF3_VERSION = 4


def to_af3_json(spec: FoldSpec) -> dict[str, Any]:
    """Convert a FoldSpec to one AlphaFold 3 JSON input object."""
    return {
        "name": spec.name,
        "modelSeeds": spec.seeds,
        "sequences": [_entity_to_af3(entity) for entity in spec.entities],
        "dialect": AF3_DIALECT,
        "version": AF3_VERSION,
    }


def write_af3_json(spec: FoldSpec, output_path: Path, *, force: bool = False) -> None:
    """Write one AlphaFold 3 JSON input file."""
    if output_path.exists() and output_path.is_dir():
        raise ExportError(f"{output_path}: --out must be a file path, not a directory")
    if output_path.exists() and not force:
        raise ExportError(f"{output_path}: file exists; pass --force to overwrite")

    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(to_af3_json(spec), indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise ExportError(f"{output_path}: could not write export: {exc}") from exc


def _entity_to_af3(entity: ProteinEntity | DnaEntity | RnaEntity | LigandEntity) -> dict[str, Any]:
    if isinstance(entity, ProteinEntity):
        return {"protein": {"id": entity.id, "sequence": entity.sequence}}
    if isinstance(entity, DnaEntity):
        return {"dna": {"id": entity.id, "sequence": entity.sequence}}
    if isinstance(entity, RnaEntity):
        return {"rna": {"id": entity.id, "sequence": entity.sequence}}
    if entity.smiles is not None:
        return {"ligand": {"id": entity.id, "smiles": entity.smiles}}
    if entity.ccd_code is not None:
        return {"ligand": {"id": entity.id, "ccdCodes": [entity.ccd_code]}}
    raise ExportError(f"{entity.id}: ligand requires smiles or ccd_code")
