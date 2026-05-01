"""Tests for FASTA ingestion."""

from pathlib import Path

import pytest

from foldfoundry.io.fasta import parse_fasta_text, read_fasta


def test_parse_fasta_text_validates_and_normalizes_sequences() -> None:
    records = parse_fasta_text(">affibody sample\nmkty\n>target\nACDE\n")

    assert [record.id for record in records] == ["affibody", "target"]
    assert [record.sequence for record in records] == ["MKTY", "ACDE"]


def test_parse_fasta_text_rejects_invalid_amino_acids() -> None:
    with pytest.raises(ValueError, match="invalid amino-acid"):
        parse_fasta_text(">bad\nMKT*\n")


def test_parse_fasta_text_rejects_duplicate_ids() -> None:
    with pytest.raises(ValueError, match="IDs must be unique"):
        parse_fasta_text(">A first\nMKT\n>A second\nACD\n")


def test_read_fasta_reports_file_context(tmp_path: Path) -> None:
    path = tmp_path / "bad.fasta"
    path.write_text(">bad\nMKT*\n", encoding="utf-8")

    with pytest.raises(Exception, match=r"bad\.fasta: invalid FASTA"):
        read_fasta(path)
