"""Tests for source-frame graft fitting utilities."""

from collections.abc import Sequence

import numpy as np
import pytest

from foldfoundry.errors import GraftError
from foldfoundry.modules.symmetry_graft import (
    AnchorFitResult,
    apply_transform,
    atom_key,
    fit_anchor_atoms,
    graft_replacement_atoms,
    kabsch_fit,
)
from foldfoundry.modules.symmetry_graft.models import AtomRecord


def test_kabsch_fit_recovers_known_inverse_transform() -> None:
    native = np.array(
        [
            [0.0, 0.0, 0.0],
            [2.0, 0.0, 0.0],
            [0.0, 3.0, 0.0],
            [0.0, 0.0, 4.0],
        ]
    )
    known = _known_transform()
    mobile = apply_transform(native, known)

    fit = kabsch_fit(mobile, native)
    fitted = apply_transform(mobile, fit)

    expected_inverse_rotation = np.array(known.rotation).T
    expected_inverse_translation = -np.array(known.translation) @ np.array(known.rotation)
    np.testing.assert_allclose(fitted, native, atol=1e-12)
    np.testing.assert_allclose(fit.rotation, expected_inverse_rotation, atol=1e-12)
    np.testing.assert_allclose(fit.translation, expected_inverse_translation, atol=1e-12)
    assert fit.anchor_count == 4
    assert fit.anchor_rmsd < 1e-12


def test_transform_application_preserves_internal_distances() -> None:
    points = np.array(
        [
            [-1.0, 2.0, 0.5],
            [4.0, 1.0, -2.0],
            [0.0, -3.0, 8.0],
            [2.0, 2.0, 2.0],
        ]
    )

    transformed = apply_transform(points, _known_transform())

    original_distances = np.linalg.norm(points[:, None, :] - points[None, :, :], axis=2)
    transformed_distances = np.linalg.norm(
        transformed[:, None, :] - transformed[None, :, :],
        axis=2,
    )
    np.testing.assert_allclose(transformed_distances, original_distances, atol=1e-12)


def test_fit_anchor_atoms_rejects_missing_or_ambiguous_anchor() -> None:
    anchor = _atom("1", "A", 1, "CA", (0.0, 0.0, 0.0))
    duplicate = _atom("1", "A", 1, "CA", (1.0, 0.0, 0.0))
    keys = [atom_key(anchor), ("1", "A", 2, None, "CA", None), ("1", "A", 3, None, "CA", None)]

    with pytest.raises(GraftError, match="ambiguous native atom keys"):
        fit_anchor_atoms([anchor, duplicate], [anchor], keys)

    with pytest.raises(GraftError, match="missing native anchor atoms"):
        fit_anchor_atoms([anchor], [anchor], keys)


def test_graft_replacement_atoms_preserves_scaffold_and_transforms_replacement() -> None:
    native_anchor_coordinates = [
        (0.0, 0.0, 0.0),
        (2.0, 0.0, 0.0),
        (0.0, 3.0, 0.0),
        (0.0, 0.0, 4.0),
    ]
    native_anchor_atoms = [
        _atom("1", "A", 1, atom_name, coordinate)
        for atom_name, coordinate in zip(
            ("N", "CA", "C", "O"),
            native_anchor_coordinates,
            strict=True,
        )
    ]
    native_scaffold_atom = _atom("1", "A", 3, "CA", (9.0, 9.0, 9.0))
    native_replaced_atom = _atom("1", "A", 2, "CA", (100.0, 100.0, 100.0))
    native_atoms = [*native_anchor_atoms, native_replaced_atom, native_scaffold_atom]

    known = _known_transform()
    model_anchor_coordinates = apply_transform(native_anchor_coordinates, known)
    model_anchor_atoms = [
        _atom("1", "A", 1, atom_name, coordinate)
        for atom_name, coordinate in zip(
            ("N", "CA", "C", "O"),
            model_anchor_coordinates,
            strict=True,
        )
    ]
    replacement_source_coordinate = np.array([[5.0, 6.0, 7.0]])
    model_replacement_coordinate = apply_transform(replacement_source_coordinate, known)[0]
    model_replacement_atom = _atom("1", "A", 2, "CA", model_replacement_coordinate)
    model_atoms = [*model_anchor_atoms, model_replacement_atom]

    fit = fit_anchor_atoms(
        native_atoms,
        model_atoms,
        [atom_key(atom) for atom in native_anchor_atoms],
    )
    engineered_atoms, result = graft_replacement_atoms(
        native_atoms,
        [model_replacement_atom],
        fit,
        remove_native_keys=[atom_key(native_replaced_atom)],
    )

    engineered_by_key = {atom_key(atom): atom for atom in engineered_atoms}
    for native_atom in [*native_anchor_atoms, native_scaffold_atom]:
        engineered_atom = engineered_by_key[atom_key(native_atom)]
        assert _coordinates(engineered_atom) == _coordinates(native_atom)
    transformed_replacement = engineered_by_key[atom_key(native_replaced_atom)]
    np.testing.assert_allclose(
        _coordinates(transformed_replacement),
        replacement_source_coordinate[0],
        atol=1e-12,
    )
    assert result.atom_count == len(native_atoms)
    assert result.preserved_atom_count == len(native_atoms) - 1
    assert result.removed_native_atom_count == 1
    assert result.inserted_atom_count == 1
    assert result.warnings == []


def _known_transform() -> AnchorFitResult:
    return AnchorFitResult(
        rotation=[
            [0.0, -1.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0],
        ],
        translation=[10.0, -2.0, 5.0],
        anchor_rmsd=0.0,
        anchor_count=4,
    )


def _atom(
    model_id: str,
    chain_id: str,
    residue_number: int,
    atom_name: str,
    coordinate: Sequence[float],
) -> AtomRecord:
    return AtomRecord(
        model_id=model_id,
        chain_id=chain_id,
        residue_name="ALA",
        residue_number=residue_number,
        insertion_code=None,
        atom_name=atom_name,
        altloc=None,
        element="C",
        x=float(coordinate[0]),
        y=float(coordinate[1]),
        z=float(coordinate[2]),
    )


def _coordinates(atom: AtomRecord) -> tuple[float, float, float]:
    return (atom.x, atom.y, atom.z)
