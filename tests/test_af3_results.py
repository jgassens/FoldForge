"""Tests for AlphaFold 3 result parsing."""

from pathlib import Path

import pytest

from foldfoundry.errors import ResultParseError
from foldfoundry.results.alphafold3 import format_af3_summary, parse_af3_results

AF3_OUTPUTS = Path(__file__).parent / "fixtures" / "af3_outputs"


def test_parse_af3_results_ranks_predictions() -> None:
    summary = parse_af3_results(AF3_OUTPUTS / "hello_fold")

    assert summary.job_name == "hello_fold"
    assert summary.backend == "alphafold3"
    assert [prediction.sample for prediction in summary.predictions] == [1, 0]
    assert [prediction.rank for prediction in summary.predictions] == [1, 2]


def test_parse_af3_results_uses_top_ranked_root_paths() -> None:
    summary = parse_af3_results(AF3_OUTPUTS / "hello_fold")
    top_prediction = summary.predictions[0]

    assert top_prediction.is_top_ranked is True
    assert top_prediction.structure_path == AF3_OUTPUTS / "hello_fold" / "hello_fold_model.cif"
    assert top_prediction.summary_confidences_path == (
        AF3_OUTPUTS / "hello_fold" / "hello_fold_summary_confidences.json"
    )


def test_parse_af3_results_reads_summary_metrics_and_plddt() -> None:
    summary = parse_af3_results(AF3_OUTPUTS / "hello_fold")
    top_prediction = summary.predictions[0]
    second_prediction = summary.predictions[1]

    assert top_prediction.ranking_score == 0.91
    assert top_prediction.ptm == 0.83
    assert top_prediction.iptm == 0.88
    assert top_prediction.fraction_disordered == 0.12
    assert top_prediction.has_clash is False
    assert top_prediction.mean_plddt == 92.0
    assert second_prediction.mean_plddt == 72.5


def test_format_af3_summary_is_deterministic() -> None:
    summary = parse_af3_results(AF3_OUTPUTS / "hello_fold")

    assert format_af3_summary(summary) == (
        "job\tbackend\trank\tseed\tsample\tranking_score\tmean_plddt\tptm\tiptm\t"
        "has_clash\tstructure\tsummary_confidences\n"
        "hello_fold\talphafold3\t1\t1234\t1\t0.910\t92.000\t0.830\t0.880\t"
        "false\thello_fold_model.cif\thello_fold_summary_confidences.json\n"
        "hello_fold\talphafold3\t2\t1234\t0\t0.720\t72.500\t0.620\t0.660\t"
        "true\tseed-1234_sample-0/hello_fold_seed-1234_sample-0_model.cif\t"
        "seed-1234_sample-0/hello_fold_seed-1234_sample-0_summary_confidences.json"
    )


def test_parse_af3_results_fails_without_ranking_scores() -> None:
    with pytest.raises(ResultParseError, match="missing"):
        parse_af3_results(AF3_OUTPUTS / "missing_ranking")
