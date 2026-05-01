"""Source-frame atom mapping and replacement helpers."""

from collections.abc import Iterable, Sequence
from dataclasses import replace

from foldfoundry.errors import GraftError
from foldfoundry.modules.symmetry_graft.fit import apply_transform, kabsch_fit
from foldfoundry.modules.symmetry_graft.graft_models import (
    AnchorFitResult,
    AtomKey,
    GraftAtomApplicationResult,
)
from foldfoundry.modules.symmetry_graft.models import AtomRecord


def atom_key(atom: AtomRecord) -> AtomKey:
    """Return the normalized key used to pair native and modeled atoms."""
    return (
        atom.model_id,
        atom.chain_id,
        atom.residue_number,
        atom.insertion_code,
        atom.atom_name,
        atom.altloc,
    )


def map_anchor_atoms(
    native_atoms: Sequence[AtomRecord],
    model_atoms: Sequence[AtomRecord],
    anchor_keys: Sequence[AtomKey],
) -> tuple[tuple[AtomRecord, ...], tuple[AtomRecord, ...]]:
    """Return native/model anchor atoms ordered by explicit normalized keys."""
    if len(anchor_keys) < 3:
        raise GraftError("at least three anchor atom keys are required")

    native_by_key = _unique_atom_map(native_atoms, label="native")
    model_by_key = _unique_atom_map(model_atoms, label="model")
    missing_native = [key for key in anchor_keys if key not in native_by_key]
    missing_model = [key for key in anchor_keys if key not in model_by_key]
    if missing_native or missing_model:
        messages: list[str] = []
        if missing_native:
            messages.append(
                "missing native anchor atoms: "
                + ", ".join(_format_atom_key(key) for key in missing_native)
            )
        if missing_model:
            messages.append(
                "missing model anchor atoms: "
                + ", ".join(_format_atom_key(key) for key in missing_model)
            )
        raise GraftError("; ".join(messages))

    return (
        tuple(native_by_key[key] for key in anchor_keys),
        tuple(model_by_key[key] for key in anchor_keys),
    )


def fit_anchor_atoms(
    native_atoms: Sequence[AtomRecord],
    model_atoms: Sequence[AtomRecord],
    anchor_keys: Sequence[AtomKey],
) -> AnchorFitResult:
    """Fit modeled anchor atoms onto native source-frame anchor atoms."""
    native_anchors, model_anchors = map_anchor_atoms(native_atoms, model_atoms, anchor_keys)
    return kabsch_fit(
        [_atom_coordinates(atom) for atom in model_anchors],
        [_atom_coordinates(atom) for atom in native_anchors],
    )


def transform_atom(atom: AtomRecord, transform: AnchorFitResult) -> AtomRecord:
    """Apply a rigid fit transform to one atom record without changing its identifier."""
    transformed = apply_transform([_atom_coordinates(atom)], transform)[0]
    return replace(
        atom,
        x=float(transformed[0]),
        y=float(transformed[1]),
        z=float(transformed[2]),
    )


def graft_replacement_atoms(
    native_atoms: Sequence[AtomRecord],
    replacement_atoms: Sequence[AtomRecord],
    transform: AnchorFitResult,
    *,
    remove_native_keys: Iterable[AtomKey] = (),
) -> tuple[tuple[AtomRecord, ...], GraftAtomApplicationResult]:
    """Replace selected native atoms with transformed model atoms, preserving the scaffold."""
    native_tuple = tuple(native_atoms)
    replacement_tuple = tuple(replacement_atoms)
    if not replacement_tuple:
        raise GraftError("at least one replacement atom is required")

    remove_keys = set(remove_native_keys)
    native_keys = {atom_key(atom) for atom in native_tuple}
    warnings = [
        "remove_native_keys not present in native atoms: "
        + ", ".join(_format_atom_key(key) for key in sorted(missing, key=_format_atom_key))
        for missing in [remove_keys - native_keys]
        if missing
    ]

    preserved_atoms = tuple(atom for atom in native_tuple if atom_key(atom) not in remove_keys)
    preserved_keys = {atom_key(atom) for atom in preserved_atoms}
    transformed_replacements = tuple(transform_atom(atom, transform) for atom in replacement_tuple)
    replacement_keys = {atom_key(atom) for atom in transformed_replacements}
    collisions = preserved_keys & replacement_keys
    if collisions:
        warnings.append(
            "replacement atom keys collide with preserved scaffold atoms: "
            + ", ".join(_format_atom_key(key) for key in sorted(collisions, key=_format_atom_key))
        )

    engineered_atoms = preserved_atoms + transformed_replacements
    return engineered_atoms, GraftAtomApplicationResult(
        atom_count=len(engineered_atoms),
        preserved_atom_count=len(preserved_atoms),
        removed_native_atom_count=len(native_tuple) - len(preserved_atoms),
        inserted_atom_count=len(transformed_replacements),
        warnings=warnings,
    )


def _unique_atom_map(atoms: Sequence[AtomRecord], *, label: str) -> dict[AtomKey, AtomRecord]:
    by_key: dict[AtomKey, AtomRecord] = {}
    duplicates: list[AtomKey] = []
    for atom in atoms:
        key = atom_key(atom)
        if key in by_key:
            duplicates.append(key)
            continue
        by_key[key] = atom
    if duplicates:
        duplicate_labels = ", ".join(
            _format_atom_key(key) for key in sorted(set(duplicates), key=_format_atom_key)
        )
        raise GraftError(f"ambiguous {label} atom keys: " + duplicate_labels)
    return by_key


def _atom_coordinates(atom: AtomRecord) -> tuple[float, float, float]:
    return (atom.x, atom.y, atom.z)


def _format_atom_key(key: AtomKey) -> str:
    model_id, chain_id, residue_number, insertion_code, atom_name, altloc = key
    residue = "?" if residue_number is None else str(residue_number)
    if insertion_code:
        residue += insertion_code
    suffix = f"/{altloc}" if altloc else ""
    return f"{model_id}:{chain_id}:{residue}:{atom_name}{suffix}"
