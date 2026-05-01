"""Federated sequence-search planning, fusion, and reranking."""

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Any

from foldfoundry.io.fasta import PROTEIN_ALPHABET
from foldfoundry.resolvers.base import ResolvedSequenceCandidate

SOURCE_WEIGHTS = {
    "local": 3.0,
    "uniprot_reviewed": 2.0,
    "uniprot_unreviewed": 1.2,
    "ncbi_refseq": 1.3,
    "ncbi_genbank": 1.0,
    "rcsb": 1.5,
    "auto": 0.3,
}


@dataclass(frozen=True, slots=True)
class QueryPlan:
    """Planned source order for one user query."""

    query: str
    query_type: str
    sources: tuple[str, ...]


class QueryPlanner:
    """Classify sequence lookup input and choose source order."""

    def plan(
        self,
        query: str,
        *,
        requested_sources: tuple[str, ...],
    ) -> QueryPlan:
        """Return a query type and ordered source list."""
        query_type = self.query_type(query)
        if query_type == "sequence":
            sources = tuple(source for source in ("local",) if source in requested_sources)
            return QueryPlan(query=query, query_type=query_type, sources=sources)
        preferred = {
            "uniprot_accession": ("uniprot", "local", "ncbi", "rcsb"),
            "ncbi_accession": ("ncbi", "local", "uniprot", "rcsb"),
            "pdb_id": ("rcsb", "local", "uniprot", "ncbi"),
            "name": requested_sources,
        }[query_type]
        return QueryPlan(
            query=query,
            query_type=query_type,
            sources=_filter_sources(preferred, requested_sources),
        )

    def query_type(self, query: str) -> str:
        """Classify a query as accession-like, PDB-like, sequence-like, or name-like."""
        normalized = query.strip()
        compact = "".join(
            line.strip() for line in normalized.splitlines() if not line.startswith(">")
        )
        upper = compact.upper()
        if len(upper) >= 20 and set(upper) <= PROTEIN_ALPHABET:
            return "sequence"
        if _UNIPROT_ACCESSION_RE.fullmatch(normalized):
            return "uniprot_accession"
        if _NCBI_ACCESSION_RE.fullmatch(normalized):
            return "ncbi_accession"
        if _PDB_ID_RE.fullmatch(normalized):
            return "pdb_id"
        return "name"


class CandidateNormalizer:
    """Normalize source-specific candidates into a common ranking schema."""

    def normalize_many(
        self,
        candidates: Iterable[ResolvedSequenceCandidate],
        *,
        query: str,
    ) -> list[ResolvedSequenceCandidate]:
        """Normalize all candidate metadata."""
        return [self.normalize(candidate, query=query) for candidate in candidates]

    def normalize(
        self,
        candidate: ResolvedSequenceCandidate,
        *,
        query: str,
    ) -> ResolvedSequenceCandidate:
        """Normalize one candidate."""
        sequence_hash = candidate.sequence_hash or _sequence_hash(candidate.sequence)
        candidate_id = (
            candidate.candidate_id or f"{candidate.source}:{candidate.accession or candidate.id}"
        )
        match_features = dict(candidate.match_features)
        match_features.update(_default_match_features(candidate, query))
        evidence = candidate.evidence or (_evidence_item(candidate, sequence_hash=sequence_hash),)
        return replace(
            candidate,
            candidate_id=candidate_id,
            sequence_hash=sequence_hash,
            query=candidate.query or query,
            match_features=match_features,
            evidence=evidence,
        )


class CandidateMerger:
    """Deduplicate candidates and merge source evidence."""

    def merge(self, candidates: list[ResolvedSequenceCandidate]) -> list[ResolvedSequenceCandidate]:
        """Merge duplicates by sequence hash and accession/cross-reference keys."""
        merged: list[ResolvedSequenceCandidate] = []
        key_to_index: dict[str, int] = {}
        for candidate in candidates:
            keys = _dedupe_keys(candidate)
            existing_index = next((key_to_index[key] for key in keys if key in key_to_index), None)
            if existing_index is None:
                key_to_index.update({key: len(merged) for key in keys})
                merged.append(candidate)
                continue
            merged_candidate = _merge_candidates(merged[existing_index], candidate)
            merged[existing_index] = merged_candidate
            key_to_index.update({key: existing_index for key in _dedupe_keys(merged_candidate)})
        return merged


class RRFRanker:
    """Rank candidates with source-weighted Reciprocal Rank Fusion."""

    def __init__(self, *, k: int = 60) -> None:
        self.k = k

    def rank(self, candidates: list[ResolvedSequenceCandidate]) -> list[ResolvedSequenceCandidate]:
        """Assign RRF scores and sort descending."""
        ranked = []
        for candidate in candidates:
            score = sum(
                _source_weight_from_evidence(item) / (self.k + int(item.get("source_rank") or 1))
                for item in candidate.evidence
            )
            ranked.append(
                replace(
                    candidate,
                    rrf_score=score,
                    final_score=score,
                    rank_explanation=(*candidate.rank_explanation, f"rrf={score:.4f}"),
                )
            )
        return sorted(ranked, key=lambda item: item.final_score, reverse=True)


class BiologyReranker:
    """Apply deterministic biology-aware ranking adjustments."""

    def rerank(
        self,
        candidates: list[ResolvedSequenceCandidate],
        *,
        query: str,
        query_type: str = "name",
    ) -> list[ResolvedSequenceCandidate]:
        """Adjust RRF ranking with transparent biology features."""
        reranked = []
        for candidate in candidates:
            adjustment, explanations = _biology_adjustment(
                candidate,
                query=query,
                query_type=query_type,
            )
            final_score = candidate.rrf_score + adjustment
            reranked.append(
                replace(
                    candidate,
                    final_score=final_score,
                    rank_explanation=(*candidate.rank_explanation, *explanations),
                )
            )
        return sorted(reranked, key=lambda item: item.final_score, reverse=True)


def rank_candidates(
    candidates: list[ResolvedSequenceCandidate],
    *,
    query: str,
    query_type: str = "name",
) -> list[ResolvedSequenceCandidate]:
    """Normalize, deduplicate, RRF-rank, and rerank candidates."""
    normalized = CandidateNormalizer().normalize_many(candidates, query=query)
    merged = CandidateMerger().merge(normalized)
    rrf_ranked = RRFRanker().rank(merged)
    return BiologyReranker().rerank(rrf_ranked, query=query, query_type=query_type)


def _sequence_hash(sequence: str) -> str:
    digest = hashlib.sha256(sequence.encode("ascii")).hexdigest()
    return f"sha256:{digest}"


def _default_match_features(candidate: ResolvedSequenceCandidate, query: str) -> dict[str, bool]:
    normalized_query = _normalize_token(query)
    query_terms = {_normalize_token(term) for term in query.split() if term}
    aliases = {_normalize_token(alias) for alias in candidate.aliases}
    names = {
        _normalize_token(candidate.name),
        _normalize_token(candidate.accession or ""),
        _normalize_token(candidate.id),
    }
    organism = _normalize_token(candidate.organism or "")
    return {
        "exact_accession": bool(
            normalized_query in names or (query_terms and bool(query_terms & names))
        ),
        "exact_alias": bool(
            normalized_query in aliases or (query_terms and bool(query_terms & aliases))
        ),
        "organism_match": bool(organism and organism in normalized_query),
        "wrong_organism": bool(_query_mentions_other_organism(normalized_query, organism)),
        "fragment": "fragment" in candidate.name.casefold(),
        "partial": "partial" in candidate.name.casefold(),
        "suspicious_length": len(candidate.sequence) < 20 or len(candidate.sequence) > 5000,
    }


def _evidence_item(candidate: ResolvedSequenceCandidate, *, sequence_hash: str) -> dict[str, Any]:
    return {
        "source": candidate.source,
        "id": candidate.id,
        "candidate_id": (
            candidate.candidate_id or f"{candidate.source}:{candidate.accession or candidate.id}"
        ),
        "source_candidate_id": (
            candidate.candidate_id or f"{candidate.source}:{candidate.accession or candidate.id}"
        ),
        "source_rank": candidate.source_rank or 1,
        "accession": candidate.accession,
        "name": candidate.name,
        "url": candidate.source_url,
        "reviewed": candidate.reviewed,
        "sequence_hash": sequence_hash,
        "organism": candidate.organism,
        "tax_id": candidate.tax_id,
        "aliases": candidate.aliases,
        "cross_references": candidate.provenance.get("cross_references", []),
    }


def _dedupe_keys(candidate: ResolvedSequenceCandidate) -> set[str]:
    keys = {f"hash:{candidate.sequence_hash}"}
    if candidate.accession:
        keys.add(f"accession:{candidate.accession.casefold()}")
    for crossref in candidate.provenance.get("cross_references", []):
        if isinstance(crossref, str):
            keys.add(f"accession:{crossref.casefold()}")
    for item in candidate.evidence:
        accession = item.get("accession")
        if isinstance(accession, str):
            keys.add(f"accession:{accession.casefold()}")
        for crossref in item.get("cross_references", []):
            if isinstance(crossref, str):
                keys.add(f"accession:{crossref.casefold()}")
    return keys


def _merge_candidates(
    current: ResolvedSequenceCandidate,
    incoming: ResolvedSequenceCandidate,
) -> ResolvedSequenceCandidate:
    canonical = _preferred_canonical(current, incoming)
    other = incoming if canonical is current else current
    evidence = _dedupe_evidence((*canonical.evidence, *other.evidence))
    aliases = tuple(sorted({*canonical.aliases, *other.aliases}))
    match_features = _merge_match_features(canonical.match_features, other.match_features)
    provenance = {**other.provenance, **canonical.provenance, "merged_evidence": evidence}
    return replace(
        canonical,
        aliases=aliases,
        evidence=evidence,
        match_features=match_features,
        provenance=provenance,
        source_rank=None,
    )


def _merge_match_features(
    first: dict[str, bool],
    second: dict[str, bool],
) -> dict[str, bool]:
    keys = set(first) | set(second)
    return {key: bool(first.get(key) or second.get(key)) for key in keys}


def _preferred_canonical(
    first: ResolvedSequenceCandidate,
    second: ResolvedSequenceCandidate,
) -> ResolvedSequenceCandidate:
    for feature in ("exact_accession", "exact_alias"):
        first_match = first.match_features.get(feature, False)
        second_match = second.match_features.get(feature, False)
        if first_match != second_match:
            return first if first_match else second
    first_weight = max(_source_weight_from_evidence(item) for item in first.evidence)
    second_weight = max(_source_weight_from_evidence(item) for item in second.evidence)
    return first if first_weight >= second_weight else second


def _dedupe_evidence(items: tuple[dict[str, Any], ...]) -> tuple[dict[str, Any], ...]:
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        key = str(item.get("candidate_id") or f"{item.get('source')}:{item.get('id')}")
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return tuple(deduped)


def _source_weight_from_evidence(item: dict[str, Any]) -> float:
    source = str(item.get("source") or "")
    if source == "uniprot":
        return SOURCE_WEIGHTS["uniprot_reviewed" if item.get("reviewed") else "uniprot_unreviewed"]
    if source == "ncbi":
        accession = str(item.get("accession") or item.get("id") or "")
        key = (
            "ncbi_refseq" if accession.startswith(("NP_", "XP_", "YP_", "WP_")) else "ncbi_genbank"
        )
        return SOURCE_WEIGHTS[key]
    return SOURCE_WEIGHTS.get(source, 1.0)


def _biology_adjustment(
    candidate: ResolvedSequenceCandidate,
    *,
    query: str,
    query_type: str,
) -> tuple[float, tuple[str, ...]]:
    score = 0.0
    explanations: list[str] = []
    features = candidate.match_features
    if features.get("exact_accession"):
        score += 0.25
        explanations.append("exact accession match")
    if features.get("exact_alias"):
        score += 0.2
        explanations.append("exact alias match")
    if features.get("organism_match"):
        score += 0.12
        explanations.append("organism match")
    if any(item.get("source") == "local" for item in candidate.evidence):
        score += 0.2
        explanations.append("local/private evidence")
    if any(item.get("source") == "uniprot" and item.get("reviewed") for item in candidate.evidence):
        score += 0.12
        explanations.append("reviewed UniProt evidence")
    if any(
        str(item.get("accession") or "").startswith(("NP_", "WP_")) for item in candidate.evidence
    ):
        score += 0.08
        explanations.append("RefSeq evidence")
    overlap = _lexical_overlap_fraction(candidate, query=query)
    if query_type == "name" and overlap > 0:
        score += 0.21 * overlap
        explanations.append("query token overlap")
    if query_type == "pdb_id" and any(item.get("source") == "rcsb" for item in candidate.evidence):
        score += 0.1
        explanations.append("structure source match")
    if features.get("fragment"):
        score -= 0.18
        explanations.append("fragment penalty")
    if features.get("partial"):
        score -= 0.14
        explanations.append("partial penalty")
    if features.get("wrong_organism"):
        score -= 0.2
        explanations.append("wrong organism penalty")
    if features.get("suspicious_length"):
        score -= 0.08
        explanations.append("length caution")
    if "ambiguous" in query.casefold():
        score -= 0.05
        explanations.append("ambiguity penalty")
    return score, tuple(explanations)


def _filter_sources(preferred: tuple[str, ...], requested: tuple[str, ...]) -> tuple[str, ...]:
    requested_set = set(requested)
    ordered = tuple(source for source in preferred if source in requested_set)
    extras = tuple(source for source in requested if source not in ordered)
    return ordered + extras


def _normalize_token(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def _lexical_overlap_fraction(candidate: ResolvedSequenceCandidate, *, query: str) -> float:
    query_tokens = _text_tokens(query)
    if not query_tokens:
        return 0.0
    candidate_tokens = _candidate_text_tokens(candidate)
    if not candidate_tokens:
        return 0.0
    matched = sum(1 for token in query_tokens if _token_matches_any(token, candidate_tokens))
    return matched / len(query_tokens)


def _candidate_text_tokens(candidate: ResolvedSequenceCandidate) -> set[str]:
    values: list[str] = [
        candidate.name,
        candidate.id,
        candidate.accession or "",
        candidate.organism or "",
        *candidate.aliases,
    ]
    for item in candidate.evidence:
        for key in ("name", "id", "accession", "organism", "tax_id"):
            value = item.get(key)
            if isinstance(value, str):
                values.append(value)
        aliases = item.get("aliases", ())
        if isinstance(aliases, tuple | list):
            values.extend(alias for alias in aliases if isinstance(alias, str))
        cross_references = item.get("cross_references", ())
        if isinstance(cross_references, tuple | list):
            values.extend(crossref for crossref in cross_references if isinstance(crossref, str))
    return {token for value in values for token in _text_tokens(value)}


def _text_tokens(value: str) -> set[str]:
    return {token for token in re.findall(r"[a-z0-9]+", value.casefold()) if len(token) >= 3}


def _token_matches_any(query_token: str, candidate_tokens: set[str]) -> bool:
    if query_token in candidate_tokens:
        return True
    if len(query_token) < 3:
        return False
    return any(query_token in token or token in query_token for token in candidate_tokens)


def _query_mentions_other_organism(query: str, organism: str) -> bool:
    known = {
        "homosapiens": "human",
        "musmusculus": "mouse",
        "rattusnorvegicus": "rat",
    }
    if not any(alias in query for alias in known.values()):
        return False
    if organism in query:
        return False
    organism_alias = known.get(organism)
    return bool(organism_alias and organism_alias not in query)


_UNIPROT_ACCESSION_RE = re.compile(
    r"(?:[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9][A-Z][A-Z0-9]{2}[0-9])",
    re.IGNORECASE,
)
_NCBI_ACCESSION_RE = re.compile(r"[A-Z]{2,3}_[0-9]+(?:\.[0-9]+)?", re.IGNORECASE)
_PDB_ID_RE = re.compile(r"[0-9][A-Z0-9]{3}", re.IGNORECASE)
