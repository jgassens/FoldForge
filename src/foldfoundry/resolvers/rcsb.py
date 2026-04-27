"""RCSB/PDB sequence resolver."""

import json
import urllib.error
import urllib.request
from typing import Any

from foldfoundry.io.fasta import parse_inline_sequence
from foldfoundry.resolvers.base import ResolvedSequenceCandidate, utc_timestamp
from foldfoundry.resolvers.query import expanded_result_limit, interleave_unique, query_variants

RCSB_SEARCH_URL = "https://search.rcsb.org/rcsbsearch/v2/query"
RCSB_CORE_POLYMER_ENTITY_URL = "https://data.rcsb.org/rest/v1/core/polymer_entity"


class RcsbResolver:
    """Resolve named proteins through RCSB search and polymer entity APIs."""

    source_name = "rcsb"

    def resolve(self, query: str, *, limit: int = 5) -> list[ResolvedSequenceCandidate]:
        """Return structured RCSB polymer entity sequence candidates."""
        variants = query_variants(query)
        hit_buckets = [self._search(variant, limit=limit) for variant in variants]
        hits = interleave_unique(
            hit_buckets,
            key=lambda hit: (hit[0], hit[1]),
            limit=expanded_result_limit(limit, len(variants)),
        )

        candidates: list[ResolvedSequenceCandidate] = []
        for pdb_id, entity_id, score, variant in hits:
            try:
                entity = self._fetch_polymer_entity(pdb_id, entity_id)
            except urllib.error.HTTPError as exc:
                if exc.code in {400, 404}:
                    continue
                raise
            sequence = _sequence_from_entity(entity)
            if sequence is None:
                continue
            try:
                parse_inline_sequence(sequence)
            except ValueError:
                continue
            name = _name_from_entity(entity) or f"{pdb_id}_{entity_id}"
            candidate_id = f"{pdb_id}_{entity_id}"
            organism, tax_id = _organism_from_entity(entity)
            cross_references = _cross_references_from_entity(entity)
            retrieved_at = utc_timestamp()
            candidates.append(
                ResolvedSequenceCandidate(
                    id=candidate_id,
                    name=name,
                    sequence=sequence,
                    source=self.source_name,
                    source_url=f"https://www.rcsb.org/structure/{pdb_id}",
                    score=score,
                    accession=candidate_id,
                    organism=organism,
                    tax_id=tax_id,
                    confidence={"rcsb_score": score},
                    provenance={
                        "resolver": self.source_name,
                        "query": query,
                        "query_variant": variant,
                        "pdb_id": pdb_id,
                        "entity_id": entity_id,
                        "organism": organism,
                        "tax_id": tax_id,
                        "cross_references": cross_references,
                        "length": len(sequence),
                        "retrieved_at": retrieved_at,
                    },
                    retrieved_at=retrieved_at,
                )
            )
        return candidates

    def _search(self, query: str, *, limit: int) -> list[tuple[str, str, float | None, str]]:
        payload = {
            "query": {
                "type": "terminal",
                "service": "full_text",
                "parameters": {"value": query},
            },
            "return_type": "polymer_entity",
            "request_options": {"paginate": {"start": 0, "rows": limit}},
        }
        response = _post_json(RCSB_SEARCH_URL, payload)
        results = response.get("result_set", [])
        hits: list[tuple[str, str, float | None, str]] = []
        if not isinstance(results, list):
            return hits
        for item in results:
            if not isinstance(item, dict):
                continue
            identifier = item.get("identifier")
            if not isinstance(identifier, str) or "_" not in identifier:
                continue
            pdb_id, entity_id = identifier.split("_", 1)
            score = item.get("score")
            hits.append(
                (pdb_id, entity_id, score if isinstance(score, float | int) else None, query)
            )
        return hits

    def _fetch_polymer_entity(self, pdb_id: str, entity_id: str) -> dict[str, Any]:
        url = f"{RCSB_CORE_POLYMER_ENTITY_URL}/{pdb_id}/{entity_id}"
        response = _get_json(url)
        return response if isinstance(response, dict) else {}


def _post_json(url: str, payload: dict[str, Any]) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return _read_json_object(response)


def _get_json(url: str) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=30) as response:
        return _read_json_object(response)


def _read_json_object(response: Any) -> dict[str, Any]:
    raw = response.read().decode("utf-8").strip()
    if not raw:
        return {}
    try:
        loaded: Any = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _sequence_from_entity(entity: dict[str, Any]) -> str | None:
    container = entity.get("entity_poly")
    if not isinstance(container, dict):
        return None
    sequence = container.get("pdbx_seq_one_letter_code_can") or container.get(
        "pdbx_seq_one_letter_code"
    )
    if not isinstance(sequence, str):
        return None
    return "".join(sequence.split()).upper()


def _name_from_entity(entity: dict[str, Any]) -> str | None:
    container = entity.get("rcsb_polymer_entity")
    if isinstance(container, dict):
        name = container.get("pdbx_description")
        if isinstance(name, str) and name:
            return name
    entity_container = entity.get("struct_asym")
    if isinstance(entity_container, dict):
        name = entity_container.get("pdbx_blank_PDB_chainid_flag")
        if isinstance(name, str) and name:
            return name
    return None


def _organism_from_entity(entity: dict[str, Any]) -> tuple[str | None, str | None]:
    sources = entity.get("rcsb_entity_source_organism")
    if not isinstance(sources, list):
        return None, None
    for source in sources:
        if not isinstance(source, dict):
            continue
        name = source.get("scientific_name")
        tax_id = source.get("ncbi_taxonomy_id")
        organism = name if isinstance(name, str) and name else None
        taxonomy = str(tax_id) if isinstance(tax_id, str | int) else None
        if organism or taxonomy:
            return organism, taxonomy
    return None, None


def _cross_references_from_entity(entity: dict[str, Any]) -> list[str]:
    identifiers = entity.get("rcsb_polymer_entity_container_identifiers")
    if not isinstance(identifiers, dict):
        return []
    refs: list[str] = []
    for key in (
        "reference_sequence_identifiers",
        "uniprot_ids",
        "reference_sequence_identifiers_database_accession",
    ):
        value = identifiers.get(key)
        refs.extend(_extract_reference_ids(value))
    return list(dict.fromkeys(refs))


def _extract_reference_ids(value: Any) -> list[str]:
    refs: list[str] = []
    if isinstance(value, str):
        refs.append(value)
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                refs.append(item)
            elif isinstance(item, dict):
                accession = item.get("database_accession") or item.get("id")
                if isinstance(accession, str):
                    refs.append(accession)
    return refs
