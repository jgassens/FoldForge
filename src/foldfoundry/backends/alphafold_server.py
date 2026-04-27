"""AlphaFold Server manual-submission export."""

import json
from pathlib import Path
from typing import Any

from foldfoundry.errors import ExportError
from foldfoundry.models import DnaEntity, FoldSpec, LigandEntity, ProteinEntity, RnaEntity

ALPHAFOLD_SERVER_URL = "https://alphafoldserver.com/"
SERVER_DIALECT = "alphafoldserver"
SERVER_VERSION = 1


def to_alphafold_server_json(
    spec: FoldSpec,
    *,
    allow_auto_sequence: bool = False,
) -> list[dict[str, Any]]:
    """Convert a FoldSpec to an AlphaFold Server JSON upload payload."""
    if not allow_auto_sequence:
        _raise_for_unverified_auto_sequences(spec)
    return [
        {
            "name": spec.name,
            "modelSeeds": [str(seed) for seed in spec.seeds],
            "sequences": [_entity_to_server(entity) for entity in spec.entities],
            "dialect": SERVER_DIALECT,
            "version": SERVER_VERSION,
        }
    ]


def write_alphafold_server_json(
    spec: FoldSpec,
    output_path: Path,
    *,
    force: bool = False,
    allow_auto_sequence: bool = False,
) -> None:
    """Write an AlphaFold Server JSON file for manual upload."""
    if output_path.exists() and output_path.is_dir():
        raise ExportError(f"{output_path}: --out must be a file path, not a directory")
    if output_path.exists() and not force:
        raise ExportError(f"{output_path}: file exists; pass --force to overwrite")

    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        rendered = to_alphafold_server_json(spec, allow_auto_sequence=allow_auto_sequence)
        output_path.write_text(
            json.dumps(rendered, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise ExportError(f"{output_path}: could not write export: {exc}") from exc


def _entity_to_server(
    entity: ProteinEntity | DnaEntity | RnaEntity | LigandEntity,
) -> dict[str, Any]:
    if isinstance(entity, ProteinEntity):
        return {"proteinChain": {"sequence": entity.sequence, "count": 1}}
    if isinstance(entity, DnaEntity):
        return {"dnaSequence": {"sequence": entity.sequence, "count": 1}}
    if isinstance(entity, RnaEntity):
        return {"rnaSequence": {"sequence": entity.sequence, "count": 1}}
    if entity.ccd_code is not None:
        return {"ligand": {"ligand": _server_ccd_code(entity.ccd_code), "count": 1}}
    raise ExportError(
        f"{entity.id}: AlphaFold Server upload JSON does not support SMILES ligands; "
        "use an allowed CCD ligand code instead"
    )


def _server_ccd_code(ccd_code: str) -> str:
    normalized = ccd_code.upper()
    if normalized.startswith("CCD_"):
        return normalized
    return f"CCD_{normalized}"


def _raise_for_unverified_auto_sequences(spec: FoldSpec) -> None:
    auto_ids = [
        entry.id
        for entry in spec.sequence_registry
        if entry.source == "auto" and not entry.verified
    ]
    if auto_ids:
        joined = ", ".join(auto_ids)
        raise ExportError(
            f"unverified auto-found sequences require explicit confirmation before export: {joined}"
        )
