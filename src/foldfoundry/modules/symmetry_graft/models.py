"""Models for structure metadata and symmetry inspection."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, field_validator

from foldfoundry.models import NonEmptyStr, StrictModel

StructureFormat = Literal["mmcif", "pdb"]
TransformSource = Literal[
    "mmcif_assembly",
    "biomt",
    "mtrix",
    "crystal_op",
    "deposited",
    "inferred",
    "manual",
]
SymmetryMode = Literal["biological_assembly", "ncs", "crystal_packing", "deposited"]


class CoordinateFrameMetadata(StrictModel):
    """Source coordinate-frame metadata preserved during inspection."""

    unit_cell: dict[str, float] = Field(default_factory=dict)
    space_group: str | None = None


class Transform(StrictModel):
    """Rigid transform available from source structure metadata."""

    id: NonEmptyStr
    name: NonEmptyStr
    rotation: list[list[float]]
    translation: list[float]
    source: TransformSource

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


class ChainSummary(StrictModel):
    """Chain-level counts from the deposited/source coordinates."""

    chain_id: NonEmptyStr
    model_id: NonEmptyStr
    residue_count: int
    atom_count: int


class SymmetryContext(StrictModel):
    """One detected symmetry or packing preservation option."""

    mode: SymmetryMode
    assembly_id: str | None = None
    description: str
    operators: list[Transform] = Field(default_factory=list)
    chain_operator_mapping: dict[str, list[str]] = Field(default_factory=dict)
    unit_cell: dict[str, float] = Field(default_factory=dict)
    space_group: str | None = None
    source_metadata: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class SymmetryInspectionReport(StrictModel):
    """Machine-readable structure symmetry inspection report."""

    schema_version: int = 1
    source_path: NonEmptyStr
    format: StructureFormat
    structure_name: str | None = None
    model_count: int
    chain_count: int
    atom_count: int
    chains: list[ChainSummary]
    coordinate_frame: CoordinateFrameMetadata
    symmetry_contexts: list[SymmetryContext]
    warnings: list[str] = Field(default_factory=list)
    dependency_versions: dict[str, str] = Field(default_factory=dict)


class AssemblyExpansionResult(StrictModel):
    """Summary for a generated biological assembly."""

    source_path: NonEmptyStr
    assembly_id: str | None = None
    atom_count: int
    chain_count: int
    operator_count: int
    chain_copy_mapping: dict[str, str]
    warnings: list[str] = Field(default_factory=list)


@dataclass(frozen=True, slots=True)
class AtomRecord:
    """Normalized atom identifier and coordinate extracted from a Gemmi structure."""

    model_id: str
    chain_id: str
    residue_name: str
    residue_number: int | None
    insertion_code: str | None
    atom_name: str
    altloc: str | None
    element: str | None
    x: float
    y: float
    z: float

    @property
    def residue_key(self) -> tuple[str, str, int | None, str | None]:
        """Return a stable model/chain/residue key."""
        return (self.model_id, self.chain_id, self.residue_number, self.insertion_code)


@dataclass(frozen=True, slots=True)
class StructureHandle:
    """Runtime-only parsed structure handle."""

    source_path: Path
    format: StructureFormat
    structure: Any
    structure_name: str | None
    coordinate_frame: CoordinateFrameMetadata
    atoms: tuple[AtomRecord, ...]
