"""Canonical FoldFoundry models."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

NonEmptyStr = Annotated[str, Field(min_length=1)]
Seed = Annotated[int, Field(strict=True, ge=1)]


class StrictModel(BaseModel):
    """Base model that rejects fields outside the slice-1 schema."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RunConfig(StrictModel):
    """Execution intent for a FoldSpec."""

    mode: Literal["export_only", "dry_run"]
    model_dir: NonEmptyStr | None = None
    database_dir: NonEmptyStr | None = None
    output_dir: NonEmptyStr | None = None
    container_image: NonEmptyStr = "alphafold3"

    @model_validator(mode="after")
    def validate_dry_run_paths(self) -> "RunConfig":
        """Require local AF3 paths for dry-run command rendering."""
        if self.mode != "dry_run":
            return self

        missing = []
        if self.model_dir is None:
            missing.append("model_dir")
        if self.database_dir is None:
            missing.append("database_dir")
        if missing:
            raise ValueError(f"dry_run requires {', '.join(missing)}")
        return self


class SequenceEntity(StrictModel):
    """Shared fields for inline sequence entities."""

    id: NonEmptyStr
    sequence: NonEmptyStr


class ProteinEntity(SequenceEntity):
    """Protein entity with an inline amino-acid sequence."""

    type: Literal["protein"]


class DnaEntity(SequenceEntity):
    """DNA entity with an inline nucleotide sequence."""

    type: Literal["dna"]


class RnaEntity(SequenceEntity):
    """RNA entity with an inline nucleotide sequence."""

    type: Literal["rna"]


class LigandEntity(StrictModel):
    """Ligand entity specified by exactly one inline ligand representation."""

    id: NonEmptyStr
    type: Literal["ligand"]
    smiles: NonEmptyStr | None = None
    ccd_code: NonEmptyStr | None = None

    @model_validator(mode="after")
    def validate_ligand_representation(self) -> "LigandEntity":
        """Require exactly one supported ligand representation."""
        has_smiles = self.smiles is not None
        has_ccd_code = self.ccd_code is not None
        if has_smiles == has_ccd_code:
            raise ValueError("ligand requires exactly one of smiles or ccd_code")
        return self


Entity = Annotated[
    ProteinEntity | DnaEntity | RnaEntity | LigandEntity,
    Field(discriminator="type"),
]


class FoldSpec(StrictModel):
    """Canonical structure-prediction job specification."""

    name: NonEmptyStr
    backend: Literal["alphafold3"]
    seeds: Annotated[list[Seed], Field(min_length=1)]
    entities: Annotated[list[Entity], Field(min_length=1)]
    run: RunConfig

    @field_validator("seeds")
    @classmethod
    def validate_unique_seeds(cls, seeds: list[int]) -> list[int]:
        """Reject duplicate model seeds."""
        if len(seeds) != len(set(seeds)):
            raise ValueError("seeds must be unique")
        return seeds

    @field_validator("entities")
    @classmethod
    def validate_unique_entity_ids(cls, entities: list[Entity]) -> list[Entity]:
        """Reject duplicate entity IDs."""
        ids = [entity.id for entity in entities]
        if len(ids) != len(set(ids)):
            raise ValueError("entity IDs must be unique")
        return entities
