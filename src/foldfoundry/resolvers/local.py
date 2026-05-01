"""Local/private sequence registry resolver."""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from foldfoundry.io.fasta import PROTEIN_ALPHABET, FastaRecord, parse_inline_sequence
from foldfoundry.resolvers.base import ResolvedSequenceCandidate, utc_timestamp


def default_registry_path() -> Path:
    """Return the default user-level private sequence registry path."""
    return Path.home() / ".foldfoundry" / "sequences.jsonl"


@dataclass(frozen=True, slots=True)
class LocalSequenceRecord:
    """One locally stored private sequence."""

    id: str
    name: str
    sequence: str
    aliases: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    verified: bool = True
    provenance: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        """Return a JSON-serializable registry record."""
        return {
            "id": self.id,
            "name": self.name,
            "sequence": self.sequence,
            "aliases": list(self.aliases),
            "tags": list(self.tags),
            "verified": self.verified,
            "provenance": self.provenance,
        }


class LocalSequenceRegistry:
    """Read and write local/private protein sequences."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_registry_path()

    def add_record(self, record: LocalSequenceRecord, *, force: bool = False) -> None:
        """Add a sequence record to the registry."""
        parse_inline_sequence(record.sequence, sequence_id=record.id)
        records = self.records()
        existing_ids = {entry.id for entry in records}
        if record.id in existing_ids and not force:
            raise ValueError(f"{record.id}: registry sequence ID already exists")
        next_records = [entry for entry in records if entry.id != record.id]
        next_records.append(record)
        self._write_records(next_records)

    def add_fasta(
        self,
        name: str,
        fasta_record: FastaRecord,
        *,
        aliases: tuple[str, ...] = (),
        tags: tuple[str, ...] = (),
        force: bool = False,
    ) -> LocalSequenceRecord:
        """Add one FASTA record to the registry."""
        record_id = _registry_id(name)
        record = LocalSequenceRecord(
            id=record_id,
            name=name,
            sequence=fasta_record.sequence,
            aliases=aliases,
            tags=tags,
            verified=True,
            provenance={
                "input": "fasta",
                "fasta_id": fasta_record.id,
                "description": fasta_record.description,
                "retrieved_at": utc_timestamp(),
            },
        )
        self.add_record(record, force=force)
        return record

    def records(self) -> list[LocalSequenceRecord]:
        """Return all valid registry records."""
        if not self.path.exists():
            return []
        records: list[LocalSequenceRecord] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            loaded = json.loads(line)
            if not isinstance(loaded, dict):
                continue
            record = _record_from_json(loaded)
            parse_inline_sequence(record.sequence, sequence_id=record.id)
            records.append(record)
        return records

    def search(self, query: str, *, limit: int = 5) -> list[ResolvedSequenceCandidate]:
        """Search local registry records by id, name, alias, or tag."""
        sequence_query = _sequence_query(query)
        terms = [term.casefold() for term in query.split() if term]
        candidates: list[ResolvedSequenceCandidate] = []
        for record in self.records():
            if sequence_query is None:
                haystack = " ".join(
                    [record.id, record.name, *record.aliases, *record.tags]
                ).casefold()
                if terms and not all(term in haystack for term in terms):
                    continue
                score = _local_match_score(query, record)
            else:
                score = _local_sequence_match_score(sequence_query, record.sequence)
                if score == 0:
                    continue
            candidates.append(_candidate_from_record(record, query=query, score=score))
        candidates.sort(key=lambda candidate: candidate.score or 0, reverse=True)
        return candidates[:limit]

    def _write_records(self, records: list[LocalSequenceRecord]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = "\n".join(json.dumps(record.to_json(), sort_keys=True) for record in records)
        self.path.write_text(payload + ("\n" if payload else ""), encoding="utf-8")


class LocalSequenceRegistryResolver:
    """Resolve protein names from a local/private sequence registry."""

    source_name = "local"

    def __init__(self, registry: LocalSequenceRegistry | None = None) -> None:
        self.registry = registry or LocalSequenceRegistry()

    def resolve(self, query: str, *, limit: int = 5) -> list[ResolvedSequenceCandidate]:
        """Return local/private candidate sequences."""
        return self.registry.search(query, limit=limit)


def _candidate_from_record(
    record: LocalSequenceRecord,
    *,
    query: str,
    score: float,
) -> ResolvedSequenceCandidate:
    return ResolvedSequenceCandidate(
        id=record.id,
        accession=record.id,
        name=record.name,
        aliases=record.aliases,
        sequence=record.sequence,
        source="local",
        source_url=f"local://{record.id}",
        score=score,
        reviewed=record.verified,
        confidence={"local_match": score},
        provenance={
            "resolver": "local",
            "query": query,
            "registry_id": record.id,
            "retrieved_at": utc_timestamp(),
            **record.provenance,
        },
        retrieved_at=utc_timestamp(),
    )


def _record_from_json(loaded: dict[str, Any]) -> LocalSequenceRecord:
    aliases = loaded.get("aliases", [])
    tags = loaded.get("tags", [])
    provenance = loaded.get("provenance", {})
    return LocalSequenceRecord(
        id=str(loaded["id"]),
        name=str(loaded["name"]),
        sequence=str(loaded["sequence"]),
        aliases=tuple(str(alias) for alias in aliases if isinstance(alias, str)),
        tags=tuple(str(tag) for tag in tags if isinstance(tag, str)),
        verified=bool(loaded.get("verified", True)),
        provenance=provenance if isinstance(provenance, dict) else {},
    )


def _registry_id(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", name).strip("_").upper()
    return cleaned or "SEQUENCE"


def _local_match_score(query: str, record: LocalSequenceRecord) -> float:
    normalized_query = query.casefold().strip()
    values = [record.id, record.name, *record.aliases, *record.tags]
    lowered = [value.casefold() for value in values]
    if normalized_query in lowered:
        return 1.0
    if any(normalized_query and normalized_query in value for value in lowered):
        return 0.9
    return 0.5


def _sequence_query(query: str) -> str | None:
    compact = "".join(
        line.strip().upper() for line in query.splitlines() if not line.lstrip().startswith(">")
    )
    if len(compact) >= 20 and set(compact) <= PROTEIN_ALPHABET:
        return compact
    return None


def _local_sequence_match_score(query: str, sequence: str) -> float:
    if query == sequence:
        return 1.0
    if query in sequence or sequence in query:
        return 0.8
    return 0.0
