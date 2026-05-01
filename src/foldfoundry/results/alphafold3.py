"""AlphaFold 3 result parsing."""

import csv
import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from foldfoundry.errors import ResultParseError
from foldfoundry.results.models import FoldResultSummary, PredictionSummary

RANKING_SUFFIX = "_ranking_scores.csv"


def parse_af3_results(run_dir: Path) -> FoldResultSummary:
    """Parse an AlphaFold 3 output directory into normalized summaries."""
    if not run_dir.exists():
        raise ResultParseError(f"{run_dir}: directory does not exist")
    if not run_dir.is_dir():
        raise ResultParseError(f"{run_dir}: expected a directory")

    ranking_path = _find_ranking_scores(run_dir)
    job_name = ranking_path.name.removesuffix(RANKING_SUFFIX)
    ranking_rows = _read_ranking_scores(ranking_path)
    predictions = [
        _parse_prediction(
            run_dir=run_dir,
            job_name=job_name,
            rank=rank,
            seed=row.seed,
            sample=row.sample,
            ranking_score=row.ranking_score,
            is_top_ranked=rank == 1,
        )
        for rank, row in enumerate(_rank_rows(ranking_rows), start=1)
    ]

    return FoldResultSummary(
        job_name=job_name,
        backend="alphafold3",
        run_dir=run_dir,
        predictions=predictions,
    )


def format_af3_summary(summary: FoldResultSummary) -> str:
    """Render a deterministic tab-separated summary table."""
    stream = io.StringIO()
    writer = csv.writer(stream, dialect="excel-tab", lineterminator="\n")
    writer.writerow(
        (
            "job",
            "backend",
            "rank",
            "seed",
            "sample",
            "ranking_score",
            "mean_plddt",
            "ptm",
            "iptm",
            "has_clash",
            "structure",
            "summary_confidences",
        )
    )
    for prediction in summary.predictions:
        writer.writerow(
            (
                summary.job_name,
                summary.backend,
                str(prediction.rank),
                str(prediction.seed),
                str(prediction.sample),
                _format_float(prediction.ranking_score),
                _format_optional_float(prediction.mean_plddt),
                _format_optional_float(prediction.ptm),
                _format_optional_float(prediction.iptm),
                _format_optional_bool(prediction.has_clash),
                _format_optional_path(summary.run_dir, prediction.structure_path),
                _format_optional_path(summary.run_dir, prediction.summary_confidences_path),
            )
        )
    return stream.getvalue().removesuffix("\n")


@dataclass(frozen=True, slots=True)
class _RankingRow:
    seed: int
    sample: int
    ranking_score: float


def _find_ranking_scores(run_dir: Path) -> Path:
    ranking_files = sorted(run_dir.glob(f"*{RANKING_SUFFIX}"))
    if not ranking_files:
        raise ResultParseError(f"{run_dir}: missing *{RANKING_SUFFIX}")
    if len(ranking_files) > 1:
        names = ", ".join(path.name for path in ranking_files)
        raise ResultParseError(f"{run_dir}: expected one ranking scores CSV, found {names}")
    return ranking_files[0]


def _read_ranking_scores(path: Path) -> list[_RankingRow]:
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except OSError as exc:
        raise ResultParseError(f"{path}: could not read ranking scores: {exc}") from exc

    if not rows:
        raise ResultParseError(f"{path}: ranking scores CSV is empty")

    required_columns = {"seed", "sample", "ranking_score"}
    missing = required_columns - set(rows[0])
    if missing:
        raise ResultParseError(f"{path}: missing columns {', '.join(sorted(missing))}")

    parsed = []
    for index, row in enumerate(rows, start=2):
        try:
            seed = _required_cell(row, "seed")
            sample = _required_cell(row, "sample")
            ranking_score = _required_cell(row, "ranking_score")
        except ValueError as exc:
            raise ResultParseError(f"{path}:{index}: {exc}") from exc

        try:
            parsed.append(
                _RankingRow(
                    seed=int(seed),
                    sample=int(sample),
                    ranking_score=float(ranking_score),
                )
            )
        except ValueError as exc:
            raise ResultParseError(f"{path}:{index}: invalid numeric ranking row: {exc}") from exc
    return parsed


def _rank_rows(rows: list[_RankingRow]) -> list[_RankingRow]:
    return sorted(rows, key=lambda row: (-row.ranking_score, row.seed, row.sample))


def _parse_prediction(
    *,
    run_dir: Path,
    job_name: str,
    rank: int,
    seed: int,
    sample: int,
    ranking_score: float,
    is_top_ranked: bool,
) -> PredictionSummary:
    sample_dir = run_dir / f"seed-{seed}_sample-{sample}"
    if not sample_dir.is_dir():
        raise ResultParseError(f"{sample_dir}: missing sample directory")

    sample_prefix = f"{job_name}_seed-{seed}_sample-{sample}"
    sample_summary_path = sample_dir / f"{sample_prefix}_summary_confidences.json"
    sample_confidences_path = sample_dir / f"{sample_prefix}_confidences.json"
    sample_structure_path = sample_dir / f"{sample_prefix}_model.cif"

    summary_path = _prefer_top_path(
        is_top_ranked,
        run_dir / f"{job_name}_summary_confidences.json",
        sample_summary_path,
    )
    confidences_path = _optional_prefer_top_path(
        is_top_ranked,
        run_dir / f"{job_name}_confidences.json",
        sample_confidences_path,
    )
    structure_path = _optional_prefer_top_path(
        is_top_ranked,
        run_dir / f"{job_name}_model.cif",
        sample_structure_path,
    )

    summary_data = _read_json_mapping(summary_path)
    confidences_data = _read_json_mapping(confidences_path) if confidences_path is not None else {}

    return PredictionSummary(
        rank=rank,
        seed=seed,
        sample=sample,
        ranking_score=ranking_score,
        ptm=_optional_float(summary_data.get("ptm"), path=summary_path, field="ptm"),
        iptm=_optional_float(summary_data.get("iptm"), path=summary_path, field="iptm"),
        fraction_disordered=_optional_float(
            summary_data.get("fraction_disordered"),
            path=summary_path,
            field="fraction_disordered",
        ),
        has_clash=_optional_bool(
            summary_data.get("has_clash"), path=summary_path, field="has_clash"
        ),
        mean_plddt=(
            _mean_plddt(confidences_data.get("atom_plddts"), path=confidences_path)
            if confidences_path is not None
            else None
        ),
        structure_path=structure_path,
        confidences_path=confidences_path,
        summary_confidences_path=summary_path,
        is_top_ranked=is_top_ranked,
    )


def _required_cell(row: dict[str, str | None], column: str) -> str:
    value = row.get(column)
    if value is None or value == "":
        raise ValueError(f"missing {column}")
    return value


def _prefer_top_path(is_top_ranked: bool, top_path: Path, sample_path: Path) -> Path:
    path = top_path if is_top_ranked and top_path.exists() else sample_path
    if not path.exists():
        raise ResultParseError(f"{path}: missing required AF3 result file")
    return path


def _optional_prefer_top_path(
    is_top_ranked: bool,
    top_path: Path,
    sample_path: Path,
) -> Path | None:
    if is_top_ranked and top_path.exists():
        return top_path
    if sample_path.exists():
        return sample_path
    return None


def _read_json_mapping(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ResultParseError(f"{path}: could not read JSON: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ResultParseError(f"{path}: invalid JSON: {exc.msg}") from exc

    if not isinstance(data, dict):
        raise ResultParseError(f"{path}: JSON document must be an object")
    return data


def _optional_float(value: object, *, path: Path, field: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ResultParseError(
            f"{path}: {field}: expected a numeric confidence value, got {value!r}"
        )
    if isinstance(value, int | float):
        return float(value)
    raise ResultParseError(f"{path}: {field}: expected a numeric confidence value, got {value!r}")


def _optional_bool(value: object, *, path: Path, field: str) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    raise ResultParseError(f"{path}: {field}: expected a boolean confidence value, got {value!r}")


def _mean_plddt(value: object, *, path: Path) -> float | None:
    if value is None:
        return None
    if not isinstance(value, list):
        raise ResultParseError(f"{path}: atom_plddts must be a list when present")

    scores = [
        _optional_float(item, path=path, field=f"atom_plddts[{index}]")
        for index, item in enumerate(value)
    ]
    if not scores:
        return None
    numeric_scores = [score for score in scores if score is not None]
    return sum(numeric_scores) / len(numeric_scores)


def _format_float(value: float) -> str:
    return f"{value:.3f}"


def _format_optional_float(value: float | None) -> str:
    return "-" if value is None else _format_float(value)


def _format_optional_bool(value: bool | None) -> str:
    if value is None:
        return "-"
    return str(value).lower()


def _format_optional_path(run_dir: Path, path: Path | None) -> str:
    if path is None:
        return "-"
    return str(path.relative_to(run_dir)) if path.is_relative_to(run_dir) else str(path)
