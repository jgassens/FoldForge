"""Biological assembly expansion helpers."""

from collections.abc import Iterable, Sequence
from dataclasses import replace
from pathlib import Path

import numpy as np

from foldfoundry.errors import StructureError
from foldfoundry.modules.symmetry_graft.models import (
    AssemblyExpansionResult,
    AtomRecord,
    CoordinateFrameMetadata,
    StructureHandle,
    SymmetryContext,
    Transform,
)
from foldfoundry.modules.symmetry_graft.structure_io import load_structure
from foldfoundry.modules.symmetry_graft.symmetry import inspect_structure


def expand_biological_assembly(
    handle: StructureHandle,
    context: SymmetryContext,
) -> tuple[tuple[AtomRecord, ...], AssemblyExpansionResult]:
    """Apply biological assembly operators to source-frame atoms."""
    if context.mode != "biological_assembly":
        raise StructureError("assembly expansion requires a biological_assembly context")
    if not context.operators:
        raise StructureError("biological assembly context has no operators")

    operators_by_id = {operator.id: operator for operator in context.operators}
    source_chain_ids = _ordered_unique(atom.chain_id for atom in handle.atoms)
    chain_operator_mapping = context.chain_operator_mapping or {
        chain_id: [operator.id for operator in context.operators] for chain_id in source_chain_ids
    }

    expanded_atoms: list[AtomRecord] = []
    chain_copy_mapping: dict[str, str] = {}
    used_chain_ids: set[str] = set()
    warnings: list[str] = []
    for source_chain_id in source_chain_ids:
        operator_ids = chain_operator_mapping.get(source_chain_id, [])
        if not operator_ids:
            warnings.append(f"chain {source_chain_id} has no assembly operators; skipped")
            continue

        source_atoms = [atom for atom in handle.atoms if atom.chain_id == source_chain_id]
        for operator_id in operator_ids:
            operator = operators_by_id.get(operator_id)
            if operator is None:
                warnings.append(
                    f"operator {operator_id} referenced for chain {source_chain_id} is missing"
                )
                continue

            output_chain_id = _copy_chain_id(
                source_chain_id,
                operator,
                used_chain_ids=used_chain_ids,
            )
            chain_copy_mapping[f"{source_chain_id}:{operator_id}"] = output_chain_id
            expanded_atoms.extend(
                transform_atom_record(atom, operator, chain_id=output_chain_id)
                for atom in source_atoms
            )

    result = AssemblyExpansionResult(
        source_path=str(handle.source_path),
        assembly_id=context.assembly_id,
        atom_count=len(expanded_atoms),
        chain_count=len({atom.chain_id for atom in expanded_atoms}),
        operator_count=len(context.operators),
        chain_copy_mapping=chain_copy_mapping,
        warnings=warnings,
    )
    return tuple(expanded_atoms), result


def expand_biological_assembly_file(
    structure_file: Path,
    *,
    assembly_id: str | None = None,
) -> tuple[tuple[AtomRecord, ...], AssemblyExpansionResult, CoordinateFrameMetadata]:
    """Load a structure file and expand one detected biological assembly."""
    handle = load_structure(structure_file)
    report = inspect_structure(structure_file)
    context = select_biological_assembly_context(report.symmetry_contexts, assembly_id=assembly_id)
    expanded_atoms, result = expand_biological_assembly(handle, context)
    return expanded_atoms, result, handle.coordinate_frame


def select_biological_assembly_context(
    contexts: Sequence[SymmetryContext],
    *,
    assembly_id: str | None = None,
) -> SymmetryContext:
    """Select a biological assembly context, requiring an ID when ambiguous."""
    biological_contexts = [context for context in contexts if context.mode == "biological_assembly"]
    if not biological_contexts:
        raise StructureError("no biological assembly metadata detected")
    if assembly_id is not None:
        for context in biological_contexts:
            if context.assembly_id == assembly_id:
                return context
        available = ", ".join(context.assembly_id or "?" for context in biological_contexts)
        raise StructureError(
            f"assembly {assembly_id!r} not found; available assemblies: {available}"
        )
    if len(biological_contexts) > 1:
        available = ", ".join(context.assembly_id or "?" for context in biological_contexts)
        raise StructureError(
            f"multiple biological assemblies detected; choose --assembly-id {available}"
        )
    return biological_contexts[0]


def transform_atom_record(
    atom: AtomRecord,
    transform: Transform,
    *,
    chain_id: str | None = None,
) -> AtomRecord:
    """Apply a source metadata transform to one atom record."""
    rotation = np.asarray(transform.rotation, dtype=np.float64)
    translation = np.asarray(transform.translation, dtype=np.float64)
    coordinate = np.asarray([atom.x, atom.y, atom.z], dtype=np.float64)
    transformed = coordinate @ rotation.T + translation
    return replace(
        atom,
        chain_id=chain_id or atom.chain_id,
        x=float(transformed[0]),
        y=float(transformed[1]),
        z=float(transformed[2]),
    )


def _copy_chain_id(
    source_chain_id: str,
    operator: Transform,
    *,
    used_chain_ids: set[str],
) -> str:
    if _is_identity_transform(operator) and source_chain_id not in used_chain_ids:
        used_chain_ids.add(source_chain_id)
        return source_chain_id

    base = _safe_chain_id(f"{source_chain_id}_{operator.id}")
    candidate = base
    counter = 2
    while candidate in used_chain_ids:
        candidate = _safe_chain_id(f"{base}_{counter}")
        counter += 1
    used_chain_ids.add(candidate)
    return candidate


def _is_identity_transform(transform: Transform) -> bool:
    rotation = np.asarray(transform.rotation, dtype=np.float64)
    translation = np.asarray(transform.translation, dtype=np.float64)
    return bool(np.allclose(rotation, np.eye(3), atol=1e-8) and np.allclose(translation, 0.0))


def _safe_chain_id(value: str) -> str:
    safe = "".join(character if character.isalnum() else "_" for character in value).strip("_")
    return safe or "copy"


def _ordered_unique(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result
