"""Normalized result summary models."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal


@dataclass(frozen=True, slots=True)
class PredictionSummary:
    """Normalized summary for one backend prediction sample."""

    rank: int
    seed: int
    sample: int
    ranking_score: float
    ptm: float | None
    iptm: float | None
    fraction_disordered: float | None
    has_clash: bool | None
    mean_plddt: float | None
    structure_path: Path | None
    confidences_path: Path | None
    summary_confidences_path: Path
    is_top_ranked: bool


@dataclass(frozen=True, slots=True)
class FoldResultSummary:
    """Normalized summary for one completed backend run directory."""

    job_name: str
    backend: Literal["alphafold3"]
    run_dir: Path
    predictions: list[PredictionSummary]
