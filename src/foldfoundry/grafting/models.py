"""Serializable grafting models for source-frame replacement workflows."""

from typing import Literal

from pydantic import Field, field_validator

from foldfoundry.models import NonEmptyStr, StrictModel

GraftMode = Literal[
    "graft_external_domain",
    "replace_local_region",
    "replace_chain",
    "decorate_existing_assembly",
]
AtomKey = tuple[str, str, int | None, str | None, str, str | None]


class AnchorFitResult(StrictModel):
    """Rigid fit that maps modeled anchor atoms into native source coordinates."""

    rotation: list[list[float]]
    translation: list[float]
    anchor_rmsd: float
    anchor_count: int

    @field_validator("rotation")
    @classmethod
    def validate_rotation_shape(cls, rotation: list[list[float]]) -> list[list[float]]:
        """Require a 3x3 rotation matrix."""
        if len(rotation) != 3 or any(len(row) != 3 for row in rotation):
            raise ValueError("rotation must be a 3x3 matrix")
        return rotation

    @field_validator("translation")
    @classmethod
    def validate_translation_shape(cls, translation: list[float]) -> list[float]:
        """Require a 3-vector translation."""
        if len(translation) != 3:
            raise ValueError("translation must be a 3-vector")
        return translation


class EditSpec(StrictModel):
    """Minimal persisted edit target spec for early grafting slices."""

    target_chains: list[NonEmptyStr] = Field(default_factory=list)
    target_residues: list[int] = Field(default_factory=list)
    graft_mode: GraftMode = "graft_external_domain"
    anchor_atom_keys: list[AtomKey] = Field(default_factory=list)
    replacement_atom_keys: list[AtomKey] = Field(default_factory=list)


class GraftAtomApplicationResult(StrictModel):
    """Summary for atom-record replacement into the source coordinate frame."""

    atom_count: int
    preserved_atom_count: int
    removed_native_atom_count: int
    inserted_atom_count: int
    warnings: list[str] = Field(default_factory=list)
