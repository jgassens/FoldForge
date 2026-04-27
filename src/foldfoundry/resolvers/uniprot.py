"""UniProtKB sequence resolver."""

import json
import urllib.parse
import urllib.request
from dataclasses import replace
from typing import Any

from foldfoundry.io.fasta import parse_inline_sequence
from foldfoundry.resolvers.base import ResolvedSequenceCandidate, utc_timestamp
from foldfoundry.resolvers.query import expanded_result_limit, interleave_unique, query_variants

UNIPROT_SEARCH_URL = "https://rest.uniprot.org/uniprotkb/search"


class UniProtKBResolver:
    """Resolve named proteins through UniProtKB REST search."""

    source_name = "uniprot"

    def resolve(self, query: str, *, limit: int = 5) -> list[ResolvedSequenceCandidate]:
        """Return UniProtKB protein sequence candidates."""
        variants = query_variants(query)
        buckets: list[list[ResolvedSequenceCandidate]] = []
        for variant in variants:
            payload = _get_json(self._search_url(variant, limit=limit))
            buckets.append(self._candidates_from_payload(payload, query=query, variant=variant))
        return interleave_unique(
            buckets,
            key=lambda candidate: candidate.accession or candidate.id,
            limit=expanded_result_limit(limit, len(variants)),
        )

    def _candidates_from_payload(
        self,
        payload: dict[str, Any],
        *,
        query: str,
        variant: str,
    ) -> list[ResolvedSequenceCandidate]:
        results = payload.get("results", [])
        if not isinstance(results, list):
            return []
        candidates: list[ResolvedSequenceCandidate] = []
        for item in results:
            if not isinstance(item, dict):
                continue
            candidate = self._candidate_from_entry(item, query=query)
            if candidate is not None:
                candidates.append(
                    replace(
                        candidate,
                        provenance={**candidate.provenance, "query_variant": variant},
                    )
                )
        return candidates

    def _search_url(self, query: str, *, limit: int) -> str:
        params = {
            "query": query,
            "format": "json",
            "size": str(limit),
            "fields": (
                "accession,id,protein_name,gene_names,organism_name,organism_id,"
                "length,reviewed,sequence,xref_refseq,xref_pdb"
            ),
        }
        return f"{UNIPROT_SEARCH_URL}?{urllib.parse.urlencode(params)}"

    def _candidate_from_entry(
        self,
        entry: dict[str, Any],
        *,
        query: str,
    ) -> ResolvedSequenceCandidate | None:
        sequence = _sequence_from_entry(entry)
        if sequence is None:
            return None
        try:
            parse_inline_sequence(sequence)
        except ValueError:
            return None
        accession = _string(entry.get("primaryAccession"))
        if accession is None:
            return None
        reviewed = entry.get("entryType") == "UniProtKB reviewed (Swiss-Prot)"
        name = _protein_name(entry) or _string(entry.get("uniProtkbId")) or accession
        organism = _organism_name(entry)
        aliases = _gene_aliases(entry)
        tax_id = _tax_id(entry)
        cross_references = _cross_references(entry)
        retrieved_at = utc_timestamp()
        return ResolvedSequenceCandidate(
            id=accession,
            accession=accession,
            name=name,
            aliases=aliases,
            organism=organism,
            tax_id=tax_id,
            sequence=sequence,
            source=self.source_name,
            source_url=f"https://www.uniprot.org/uniprotkb/{accession}/entry",
            score=None,
            reviewed=reviewed,
            confidence={
                "reviewed_bonus": reviewed,
                "name_match": _name_match_score(query, name),
            },
            provenance={
                "resolver": self.source_name,
                "query": query,
                "accession": accession,
                "organism": organism,
                "tax_id": tax_id,
                "reviewed": reviewed,
                "cross_references": cross_references,
                "length": len(sequence),
                "retrieved_at": retrieved_at,
            },
            retrieved_at=retrieved_at,
        )


def _get_json(url: str) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read().decode("utf-8").strip()
    if not raw:
        return {}
    try:
        loaded: Any = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _sequence_from_entry(entry: dict[str, Any]) -> str | None:
    container = entry.get("sequence")
    if not isinstance(container, dict):
        return None
    sequence = container.get("value")
    return sequence.upper() if isinstance(sequence, str) else None


def _protein_name(entry: dict[str, Any]) -> str | None:
    description = entry.get("proteinDescription")
    if not isinstance(description, dict):
        return None
    recommended = description.get("recommendedName")
    if isinstance(recommended, dict):
        full_name = _full_name_value(recommended)
        if full_name is not None:
            return full_name
    submissions = description.get("submissionNames")
    if isinstance(submissions, list):
        for submission in submissions:
            if isinstance(submission, dict):
                full_name = _full_name_value(submission)
                if full_name is not None:
                    return full_name
    return None


def _full_name_value(container: dict[str, Any]) -> str | None:
    full_name = container.get("fullName")
    if not isinstance(full_name, dict):
        return None
    return _string(full_name.get("value"))


def _organism_name(entry: dict[str, Any]) -> str | None:
    organism = entry.get("organism")
    if not isinstance(organism, dict):
        return None
    return _string(organism.get("scientificName"))


def _tax_id(entry: dict[str, Any]) -> str | None:
    organism = entry.get("organism")
    if not isinstance(organism, dict):
        return None
    taxon_id = organism.get("taxonId")
    if isinstance(taxon_id, str | int):
        return str(taxon_id)
    return None


def _gene_aliases(entry: dict[str, Any]) -> tuple[str, ...]:
    genes = entry.get("genes")
    aliases: list[str] = []
    if isinstance(genes, list):
        for gene in genes:
            if not isinstance(gene, dict):
                continue
            for key in ("geneName", "orderedLocusNames", "orfNames", "synonyms"):
                value = gene.get(key)
                if isinstance(value, dict):
                    name = _string(value.get("value"))
                    if name:
                        aliases.append(name)
                elif isinstance(value, list):
                    for item in value:
                        if isinstance(item, dict):
                            name = _string(item.get("value"))
                            if name:
                                aliases.append(name)
    return tuple(dict.fromkeys(aliases))


def _cross_references(entry: dict[str, Any]) -> list[str]:
    references = entry.get("uniProtKBCrossReferences")
    cross_refs: list[str] = []
    if not isinstance(references, list):
        return cross_refs
    for reference in references:
        if not isinstance(reference, dict):
            continue
        ref_id = _string(reference.get("id"))
        if ref_id:
            cross_refs.append(ref_id)
    return cross_refs


def _string(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _name_match_score(query: str, name: str) -> float:
    query_terms = {term.casefold() for term in query.split() if term}
    if not query_terms:
        return 0.0
    name_text = name.casefold()
    matched = sum(1 for term in query_terms if term in name_text)
    return matched / len(query_terms)
