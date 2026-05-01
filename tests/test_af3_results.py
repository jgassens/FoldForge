"""Tests for AlphaFold 3 result parsing."""

import shutil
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


def test_parse_af3_results_fails_with_duplicate_ranking_csvs(tmp_path: Path) -> None:
    run_dir = _write_minimal_af3_output(tmp_path)
    (run_dir / "other_ranking_scores.csv").write_text(
        "seed,sample,ranking_score\n1,0,0.1\n",
        encoding="utf-8",
    )

    with pytest.raises(ResultParseError, match="expected one ranking scores CSV"):
        parse_af3_results(run_dir)


def test_parse_af3_results_fails_with_empty_ranking_csv(tmp_path: Path) -> None:
    run_dir = _write_minimal_af3_output(tmp_path)
    (run_dir / "minimal_ranking_scores.csv").write_text(
        "seed,sample,ranking_score\n",
        encoding="utf-8",
    )

    with pytest.raises(ResultParseError, match="ranking scores CSV is empty"):
        parse_af3_results(run_dir)


def test_parse_af3_results_fails_with_missing_ranking_columns(tmp_path: Path) -> None:
    run_dir = _write_minimal_af3_output(tmp_path)
    (run_dir / "minimal_ranking_scores.csv").write_text(
        "seed,ranking_score\n1,0.5\n",
        encoding="utf-8",
    )

    with pytest.raises(ResultParseError, match="missing columns sample"):
        parse_af3_results(run_dir)


def test_parse_af3_results_fails_with_invalid_numeric_ranking_row(tmp_path: Path) -> None:
    run_dir = _write_minimal_af3_output(tmp_path)
    (run_dir / "minimal_ranking_scores.csv").write_text(
        "seed,sample,ranking_score\n1,not-a-sample,0.5\n",
        encoding="utf-8",
    )

    with pytest.raises(ResultParseError, match="invalid numeric ranking row"):
        parse_af3_results(run_dir)


def test_parse_af3_results_preserves_missing_ranking_cell_context(tmp_path: Path) -> None:
    run_dir = _write_minimal_af3_output(tmp_path)
    (run_dir / "minimal_ranking_scores.csv").write_text(
        "seed,sample,ranking_score\n1,,0.5\n",
        encoding="utf-8",
    )

    with pytest.raises(ResultParseError, match=r"minimal_ranking_scores\.csv:2: missing sample"):
        parse_af3_results(run_dir)


def test_parse_af3_results_fails_with_missing_sample_directory(tmp_path: Path) -> None:
    run_dir = _write_minimal_af3_output(tmp_path)
    shutil.rmtree(run_dir / "seed-1_sample-0")

    with pytest.raises(ResultParseError, match="missing sample directory"):
        parse_af3_results(run_dir)


def test_parse_af3_results_fails_with_invalid_summary_json(tmp_path: Path) -> None:
    run_dir = _write_minimal_af3_output(tmp_path)
    (run_dir / "seed-1_sample-0" / "minimal_seed-1_sample-0_summary_confidences.json").write_text(
        "{",
        encoding="utf-8",
    )

    with pytest.raises(ResultParseError, match="invalid JSON"):
        parse_af3_results(run_dir)


def test_parse_af3_results_fails_with_non_object_summary_json(tmp_path: Path) -> None:
    run_dir = _write_minimal_af3_output(tmp_path)
    (run_dir / "seed-1_sample-0" / "minimal_seed-1_sample-0_summary_confidences.json").write_text(
        "[]",
        encoding="utf-8",
    )

    with pytest.raises(ResultParseError, match="JSON document must be an object"):
        parse_af3_results(run_dir)


def test_parse_af3_results_fails_with_boolean_numeric_metric(tmp_path: Path) -> None:
    run_dir = _write_minimal_af3_output(tmp_path)
    (run_dir / "seed-1_sample-0" / "minimal_seed-1_sample-0_summary_confidences.json").write_text(
        '{"ptm": true, "iptm": 0.2, "fraction_disordered": 0.0, "has_clash": false}',
        encoding="utf-8",
    )

    with pytest.raises(
        ResultParseError,
        match=r"summary_confidences\.json: ptm: expected a numeric confidence value",
    ):
        parse_af3_results(run_dir)


def test_parse_af3_results_fails_with_non_list_atom_plddts(tmp_path: Path) -> None:
    run_dir = _write_minimal_af3_output(tmp_path)
    (run_dir / "seed-1_sample-0" / "minimal_seed-1_sample-0_confidences.json").write_text(
        '{"atom_plddts": 90.0}',
        encoding="utf-8",
    )

    with pytest.raises(
        ResultParseError,
        match=r"confidences\.json: atom_plddts must be a list",
    ):
        parse_af3_results(run_dir)


def test_parse_af3_results_allows_missing_optional_confidence_json(tmp_path: Path) -> None:
    run_dir = _write_minimal_af3_output(tmp_path)
    (run_dir / "seed-1_sample-0" / "minimal_seed-1_sample-0_confidences.json").unlink()

    summary = parse_af3_results(run_dir)

    assert summary.predictions[0].confidences_path is None
    assert summary.predictions[0].mean_plddt is None
    assert "\t-\t0.100\t0.200" in format_af3_summary(summary)


def _write_minimal_af3_output(tmp_path: Path) -> Path:
    run_dir = tmp_path / "minimal"
    sample_dir = run_dir / "seed-1_sample-0"
    sample_dir.mkdir(parents=True)
    (run_dir / "minimal_ranking_scores.csv").write_text(
        "seed,sample,ranking_score\n1,0,0.5\n",
        encoding="utf-8",
    )
    (sample_dir / "minimal_seed-1_sample-0_summary_confidences.json").write_text(
        '{"ptm": 0.1, "iptm": 0.2, "fraction_disordered": 0.0, "has_clash": false}',
        encoding="utf-8",
    )
    (sample_dir / "minimal_seed-1_sample-0_confidences.json").write_text(
        '{"atom_plddts": [80.0, 82.0]}',
        encoding="utf-8",
    )
    (sample_dir / "minimal_seed-1_sample-0_model.cif").write_text(
        "data_minimal\n#\n",
        encoding="utf-8",
    )
    return run_dir
