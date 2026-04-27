"""NCBI Protein sequence resolver using E-utilities."""

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any, cast

from foldfoundry.config import (
    NCBI_API_KEY_NAMES,
    NCBI_EMAIL_NAMES,
    NCBI_TOOL_NAMES,
    local_config_value,
)
from foldfoundry.io.fasta import FastaRecord, parse_fasta_text
from foldfoundry.resolvers.base import (
    ResolvedSequenceCandidate,
    ResolverConfigError,
    utc_timestamp,
)
from foldfoundry.resolvers.query import expanded_result_limit, interleave_unique, query_variants

NCBI_EUTILS_BASE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
TRANSIENT_HTTP_CODES = {429, 500, 502, 503, 504}


class NcbiProteinResolver:
    """Resolve named proteins through NCBI Protein E-utilities."""

    source_name = "ncbi"

    def __init__(
        self,
        *,
        tool: str | None = None,
        email: str | None = None,
        api_key: str | None = None,
        rate_limit_seconds: float | None = None,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.tool = tool or local_config_value(NCBI_TOOL_NAMES) or "foldfoundry"
        self.email = email or local_config_value(NCBI_EMAIL_NAMES)
        self.api_key = api_key or local_config_value(NCBI_API_KEY_NAMES)
        self.rate_limit_seconds = (
            rate_limit_seconds
            if rate_limit_seconds is not None
            else (0.11 if self.api_key else 0.34)
        )
        self._sleeper = sleeper
        self._last_request_time = 0.0

    def resolve(self, query: str, *, limit: int = 5) -> list[ResolvedSequenceCandidate]:
        """Return NCBI Protein sequence candidates."""
        if not self.email:
            raise ResolverConfigError("NCBI resolver requires NCBI_EMAIL")
        variants = query_variants(query)
        id_buckets = [
            [(uid, variant) for uid in self._search_ids(variant, limit=limit)]
            for variant in variants
        ]
        id_hits = interleave_unique(
            id_buckets,
            key=lambda hit: hit[0],
            limit=expanded_result_limit(limit, len(variants)),
        )
        ids = [uid for uid, _variant in id_hits]
        if not ids:
            return []
        query_variant_by_uid = dict(id_hits)
        summaries = self._summaries(ids)
        fasta_records = self._fetch_fasta(ids)
        candidates: list[ResolvedSequenceCandidate] = []
        for index, record in enumerate(fasta_records):
            summary = _summary_for_record(record, summaries, ids, index)
            uid = ids[index] if index < len(ids) else None
            candidate = self._candidate_from_record(
                record,
                summary=summary,
                uid=uid,
                query=query,
                query_variant=query_variant_by_uid.get(uid) if uid else None,
            )
            if candidate is not None:
                candidates.append(candidate)
        return candidates

    def _search_ids(self, query: str, *, limit: int) -> list[str]:
        params = self._base_params(
            db="protein",
            term=query,
            retmode="json",
            retmax=str(limit),
        )
        loaded = self._get_json(f"{NCBI_EUTILS_BASE_URL}/esearch.fcgi", params)
        result = loaded.get("esearchresult")
        if not isinstance(result, dict):
            return []
        id_list = result.get("idlist")
        if not isinstance(id_list, list):
            return []
        return [str(uid) for uid in id_list if isinstance(uid, str | int)]

    def _summaries(self, ids: list[str]) -> dict[str, dict[str, Any]]:
        params = self._base_params(
            db="protein",
            id=",".join(ids),
            retmode="json",
        )
        loaded = self._get_json(f"{NCBI_EUTILS_BASE_URL}/esummary.fcgi", params)
        result = loaded.get("result")
        if not isinstance(result, dict):
            return {}
        summaries: dict[str, dict[str, Any]] = {}
        for uid in ids:
            item = result.get(uid)
            if isinstance(item, dict):
                summaries[uid] = item
        return summaries

    def _fetch_fasta(self, ids: list[str]) -> list[FastaRecord]:
        params = self._base_params(
            db="protein",
            id=",".join(ids),
            rettype="fasta",
            retmode="text",
        )
        text = self._get_text(f"{NCBI_EUTILS_BASE_URL}/efetch.fcgi", params)
        if not text.strip():
            return []
        try:
            return parse_fasta_text(text)
        except ValueError:
            return []

    def _candidate_from_record(
        self,
        record: FastaRecord,
        *,
        summary: dict[str, Any] | None,
        uid: str | None,
        query: str,
        query_variant: str | None,
    ) -> ResolvedSequenceCandidate | None:
        accession = _summary_string(summary, "accessionversion") or record.id
        name = _summary_string(summary, "title") or record.description
        organism = _summary_string(summary, "organism")
        tax_id = _summary_tax_id(summary)
        reference_status = _reference_status(accession)
        retrieved_at = utc_timestamp()
        return ResolvedSequenceCandidate(
            id=accession,
            accession=accession,
            name=name,
            organism=organism,
            tax_id=tax_id,
            sequence=record.sequence,
            source=self.source_name,
            source_url=f"https://www.ncbi.nlm.nih.gov/protein/{accession}",
            reviewed=None,
            confidence={
                "name_match": _name_match_score(query, name),
                "reference_status": reference_status,
            },
            provenance={
                "resolver": self.source_name,
                "query": query,
                "query_variant": query_variant,
                "accession": accession,
                "uid": uid,
                "organism": organism,
                "tax_id": tax_id,
                "reference_status": reference_status,
                "length": len(record.sequence),
                "retrieved_at": retrieved_at,
            },
            retrieved_at=retrieved_at,
        )

    def _base_params(self, **params: str) -> dict[str, str]:
        merged = {"tool": self.tool, "email": self.email or "", **params}
        if self.api_key:
            merged["api_key"] = self.api_key
        return merged

    def _get_json(self, url: str, params: dict[str, str]) -> dict[str, Any]:
        raw = self._get_text(url, params)
        if not raw.strip():
            return {}
        try:
            loaded: Any = json.loads(raw)
        except json.JSONDecodeError:
            return {}
        return loaded if isinstance(loaded, dict) else {}

    def _get_text(self, url: str, params: dict[str, str]) -> str:
        full_url = f"{url}?{urllib.parse.urlencode(params)}"
        last_error: urllib.error.HTTPError | None = None
        for attempt in range(3):
            self._rate_limit()
            try:
                request = urllib.request.Request(full_url)
                with urllib.request.urlopen(request, timeout=30) as response:
                    return cast(str, response.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                if exc.code not in TRANSIENT_HTTP_CODES:
                    raise
                last_error = exc
                self._sleeper(2**attempt * self.rate_limit_seconds)
        if last_error is not None:
            raise last_error
        return ""

    def _rate_limit(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_request_time
        if elapsed < self.rate_limit_seconds:
            self._sleeper(self.rate_limit_seconds - elapsed)
        self._last_request_time = time.monotonic()


def _summary_for_record(
    record: FastaRecord,
    summaries: dict[str, dict[str, Any]],
    ids: list[str],
    index: int,
) -> dict[str, Any] | None:
    for summary in summaries.values():
        if _summary_string(summary, "accessionversion") == record.id:
            return summary
    if index < len(ids):
        return summaries.get(ids[index])
    return None


def _summary_string(summary: dict[str, Any] | None, key: str) -> str | None:
    if summary is None:
        return None
    value = summary.get(key)
    return value if isinstance(value, str) and value else None


def _summary_tax_id(summary: dict[str, Any] | None) -> str | None:
    if summary is None:
        return None
    value = summary.get("taxid") or summary.get("tax_id")
    if isinstance(value, str | int):
        return str(value)
    return None


def _reference_status(accession: str) -> str:
    if accession.startswith(("NP_", "WP_", "YP_")):
        return "refseq_curated"
    if accession.startswith("XP_"):
        return "refseq_predicted"
    return "genbank"


def _name_match_score(query: str, name: str) -> float:
    query_terms = {term.casefold() for term in query.split() if term}
    if not query_terms:
        return 0.0
    name_text = name.casefold()
    matched = sum(1 for term in query_terms if term in name_text)
    return matched / len(query_terms)
