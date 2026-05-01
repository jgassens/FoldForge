"""Atom and chain indexing helpers for parsed structures."""

from collections import defaultdict
from typing import Any

from foldfoundry.modules.symmetry_graft.models import AtomRecord, ChainSummary


def index_structure_atoms(structure: Any) -> tuple[AtomRecord, ...]:
    """Return normalized atom records from a Gemmi structure hierarchy."""
    records: list[AtomRecord] = []
    for model_index, model in enumerate(structure, start=1):
        model_id = _model_id(model, model_index)
        for chain in model:
            chain_id = str(getattr(chain, "name", "") or "?")
            for residue in chain:
                seqid = getattr(residue, "seqid", None)
                residue_number = _optional_int(getattr(seqid, "num", None))
                insertion_code = _normalize_optional(getattr(seqid, "icode", None))
                residue_name = str(getattr(residue, "name", "") or "?")
                for atom in residue:
                    position = getattr(atom, "pos", None)
                    element = getattr(atom, "element", None)
                    records.append(
                        AtomRecord(
                            model_id=model_id,
                            chain_id=chain_id,
                            residue_name=residue_name,
                            residue_number=residue_number,
                            insertion_code=insertion_code,
                            atom_name=str(getattr(atom, "name", "") or "?"),
                            altloc=_normalize_optional(getattr(atom, "altloc", None)),
                            element=_normalize_optional(getattr(element, "name", None)),
                            x=float(getattr(position, "x", 0.0)),
                            y=float(getattr(position, "y", 0.0)),
                            z=float(getattr(position, "z", 0.0)),
                        )
                    )
    return tuple(records)


def summarize_chains(atoms: tuple[AtomRecord, ...]) -> list[ChainSummary]:
    """Summarize atom and residue counts per model/chain."""
    atoms_by_chain: dict[tuple[str, str], int] = defaultdict(int)
    residues_by_chain: dict[tuple[str, str], set[tuple[str, str, int | None, str | None]]] = (
        defaultdict(set)
    )
    for atom in atoms:
        key = (atom.model_id, atom.chain_id)
        atoms_by_chain[key] += 1
        residues_by_chain[key].add(atom.residue_key)

    return [
        ChainSummary(
            model_id=model_id,
            chain_id=chain_id,
            atom_count=atoms_by_chain[(model_id, chain_id)],
            residue_count=len(residues_by_chain[(model_id, chain_id)]),
        )
        for model_id, chain_id in sorted(atoms_by_chain)
    ]


def _model_id(model: Any, fallback_index: int) -> str:
    name = getattr(model, "name", None)
    if name is None or str(name).strip() == "":
        return str(fallback_index)
    return str(name)


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _normalize_optional(value: object) -> str | None:
    if value is None:
        return None
    normalized = str(value).strip()
    if normalized in {"", ".", "?", "\x00"}:
        return None
    return normalized
