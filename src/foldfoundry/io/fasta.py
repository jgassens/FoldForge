"""FASTA parsing helpers for builder inputs."""

from dataclasses import dataclass
from pathlib import Path

from foldfoundry.errors import YamlLoadError

PROTEIN_ALPHABET = frozenset("ACDEFGHIKLMNPQRSTVWYX")


@dataclass(frozen=True, slots=True)
class FastaRecord:
    """One parsed FASTA sequence record."""

    id: str
    description: str
    sequence: str


def parse_fasta_text(text: str) -> list[FastaRecord]:
    """Parse protein FASTA text and validate sequence IDs and residues."""
    records: list[FastaRecord] = []
    current_header: str | None = None
    current_lines: list[str] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(">"):
            _append_record(records, current_header, current_lines)
            current_header = line[1:].strip()
            current_lines = []
            continue
        if current_header is None:
            raise ValueError("FASTA sequence data must start with a header line")
        current_lines.append(line)

    _append_record(records, current_header, current_lines)
    if not records:
        raise ValueError("FASTA input must contain at least one sequence")

    ids = [record.id for record in records]
    if len(ids) != len(set(ids)):
        raise ValueError("FASTA record IDs must be unique")
    return records


def read_fasta(path: Path) -> list[FastaRecord]:
    """Read and parse a protein FASTA file."""
    try:
        return parse_fasta_text(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise YamlLoadError(f"{path}: FASTA file not found") from exc
    except OSError as exc:
        raise YamlLoadError(f"{path}: could not read FASTA file: {exc}") from exc
    except ValueError as exc:
        raise YamlLoadError(f"{path}: invalid FASTA: {exc}") from exc


def parse_inline_sequence(sequence: str, *, sequence_id: str = "A") -> FastaRecord:
    """Validate one inline protein sequence."""
    normalized = _normalize_sequence(sequence)
    _validate_sequence(normalized)
    return FastaRecord(id=sequence_id, description=sequence_id, sequence=normalized)


def _append_record(
    records: list[FastaRecord],
    header: str | None,
    sequence_lines: list[str],
) -> None:
    if header is None:
        return
    if not header:
        raise ValueError("FASTA header must not be empty")
    sequence = _normalize_sequence("".join(sequence_lines))
    _validate_sequence(sequence)
    record_id = header.split(maxsplit=1)[0]
    records.append(FastaRecord(id=record_id, description=header, sequence=sequence))


def _normalize_sequence(sequence: str) -> str:
    return "".join(sequence.split()).upper()


def _validate_sequence(sequence: str) -> None:
    if not sequence:
        raise ValueError("sequence must not be empty")
    invalid = sorted(set(sequence) - PROTEIN_ALPHABET)
    if invalid:
        joined = ", ".join(invalid)
        raise ValueError(f"sequence contains invalid amino-acid symbols: {joined}")
