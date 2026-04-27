"""Tests for federated sequence resolver sources."""

import urllib.parse
from pathlib import Path
from typing import Any

import pytest

import foldfoundry.resolvers.uniprot as uniprot_module
from foldfoundry.io.fasta import FastaRecord
from foldfoundry.resolvers import (
    LocalSequenceRegistry,
    LocalSequenceRegistryResolver,
    MultiSourceResolver,
    NcbiProteinResolver,
    ResolvedSequenceCandidate,
    ResolverConfigError,
    UniProtKBResolver,
)


def test_local_sequence_registry_adds_and_searches_private_sequence(tmp_path: Path) -> None:
    registry = LocalSequenceRegistry(tmp_path / "sequences.jsonl")

    record = registry.add_fasta(
        "HER2 nanobody 27A05",
        FastaRecord(id="vhh", description="vhh test sequence", sequence="MKT"),
        aliases=("anti her2 nanobody",),
        tags=("nanobody",),
    )

    candidates = LocalSequenceRegistryResolver(registry).resolve("anti her2 nanobody")

    assert record.id == "HER2_NANOBODY_27A05"
    assert candidates[0].source == "local"
    assert candidates[0].id == "HER2_NANOBODY_27A05"
    assert candidates[0].sequence == "MKT"


def test_uniprot_resolver_parses_uniprotkb_result(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get_json(url: str) -> dict[str, Any]:
        assert "rest.uniprot.org/uniprotkb/search" in url
        return {
            "results": [
                {
                    "primaryAccession": "P04626",
                    "uniProtkbId": "ERBB2_HUMAN",
                    "entryType": "UniProtKB reviewed (Swiss-Prot)",
                    "proteinDescription": {
                        "recommendedName": {
                            "fullName": {"value": "Receptor tyrosine-protein kinase erbB-2"}
                        }
                    },
                    "organism": {"scientificName": "Homo sapiens"},
                    "sequence": {"value": "MKT"},
                }
            ]
        }

    monkeypatch.setattr(uniprot_module, "_get_json", fake_get_json)

    candidates = UniProtKBResolver().resolve("HER2 receptor")

    assert candidates[0].id == "P04626"
    assert candidates[0].source == "uniprot"
    assert candidates[0].reviewed is True
    assert candidates[0].organism == "Homo sapiens"
    assert candidates[0].provenance["accession"] == "P04626"


def test_uniprot_resolver_relaxes_extra_query_terms(monkeypatch: pytest.MonkeyPatch) -> None:
    requested_queries: list[str] = []

    def fake_get_json(url: str) -> dict[str, Any]:
        params = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        query = params["query"][0]
        requested_queries.append(query)
        if query != "target molecule":
            return {"results": []}
        return {
            "results": [
                {
                    "primaryAccession": "A0A000TAR",
                    "uniProtkbId": "TARGET_EXAMPLE",
                    "entryType": "UniProtKB unreviewed (TrEMBL)",
                    "proteinDescription": {
                        "submissionNames": [{"fullName": {"value": "Target-binding scaffold"}}]
                    },
                    "organism": {"scientificName": "Synthetic construct"},
                    "sequence": {"value": "MKT"},
                }
            ]
        }

    monkeypatch.setattr(uniprot_module, "_get_json", fake_get_json)

    candidates = UniProtKBResolver().resolve("modifier target molecule", limit=1)

    assert requested_queries[:2] == ["modifier target molecule", "target molecule"]
    assert candidates[0].id == "A0A000TAR"
    assert candidates[0].provenance["query"] == "modifier target molecule"
    assert candidates[0].provenance["query_variant"] == "target molecule"


def test_ncbi_resolver_requires_email(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("foldfoundry.resolvers.ncbi.local_config_value", lambda names: None)

    with pytest.raises(ResolverConfigError, match="NCBI_EMAIL"):
        NcbiProteinResolver(rate_limit_seconds=0).resolve("HER2", limit=1)


def test_ncbi_resolver_parses_summary_and_fasta(monkeypatch: pytest.MonkeyPatch) -> None:
    resolver = NcbiProteinResolver(
        tool="foldfoundry-test",
        email="lab@example.edu",
        rate_limit_seconds=0,
    )

    def fake_get_json(url: str, params: dict[str, str]) -> dict[str, Any]:
        assert params["tool"] == "foldfoundry-test"
        assert params["email"] == "lab@example.edu"
        if url.endswith("esearch.fcgi"):
            return {"esearchresult": {"idlist": ["123"]}}
        return {
            "result": {
                "uids": ["123"],
                "123": {
                    "accessionversion": "ABC123.1",
                    "title": "anti-HER2 nanobody synthetic construct",
                    "organism": "synthetic construct",
                },
            }
        }

    def fake_get_text(url: str, params: dict[str, str]) -> str:
        assert url.endswith("efetch.fcgi")
        return ">ABC123.1 anti-HER2 nanobody synthetic construct\nMKT\n"

    monkeypatch.setattr(resolver, "_get_json", fake_get_json)
    monkeypatch.setattr(resolver, "_get_text", fake_get_text)

    candidates = resolver.resolve("anti HER2 nanobody", limit=1)

    assert candidates[0].id == "ABC123.1"
    assert candidates[0].source == "ncbi"
    assert candidates[0].organism == "synthetic construct"
    assert candidates[0].provenance["uid"] == "123"


def test_ncbi_resolver_relaxes_extra_query_terms(monkeypatch: pytest.MonkeyPatch) -> None:
    resolver = NcbiProteinResolver(
        tool="foldfoundry-test",
        email="lab@example.edu",
        rate_limit_seconds=0,
    )
    requested_terms: list[str] = []

    def fake_get_json(url: str, params: dict[str, str]) -> dict[str, Any]:
        if url.endswith("esearch.fcgi"):
            requested_terms.append(params["term"])
            if params["term"] == "target molecule":
                return {"esearchresult": {"idlist": ["456"]}}
            return {"esearchresult": {"idlist": []}}
        return {
            "result": {
                "uids": ["456"],
                "456": {
                    "accessionversion": "DEF456.1",
                    "title": "Target-binding scaffold",
                    "organism": "synthetic construct",
                },
            }
        }

    def fake_get_text(url: str, params: dict[str, str]) -> str:
        assert url.endswith("efetch.fcgi")
        return ">DEF456.1 Target-binding scaffold\nMKT\n"

    monkeypatch.setattr(resolver, "_get_json", fake_get_json)
    monkeypatch.setattr(resolver, "_get_text", fake_get_text)

    candidates = resolver.resolve("modifier target molecule", limit=1)

    assert requested_terms[:2] == ["modifier target molecule", "target molecule"]
    assert candidates[0].id == "DEF456.1"
    assert candidates[0].provenance["query"] == "modifier target molecule"
    assert candidates[0].provenance["query_variant"] == "target molecule"


def test_multi_source_resolver_groups_candidates_and_warns_on_missing_config() -> None:
    class FakeLocalResolver:
        source_name = "local"

        def resolve(self, query: str, *, limit: int = 5) -> list[ResolvedSequenceCandidate]:
            return [
                ResolvedSequenceCandidate(
                    id="LOCAL_HER2",
                    name="Local HER2 binder",
                    sequence="MKT",
                    source="local",
                    source_url="local://LOCAL_HER2",
                )
            ]

    class MissingConfigResolver:
        source_name = "ncbi"

        def resolve(self, query: str, *, limit: int = 5) -> list[ResolvedSequenceCandidate]:
            raise ResolverConfigError("NCBI resolver requires NCBI_EMAIL")

    result = MultiSourceResolver(
        {"local": FakeLocalResolver(), "ncbi": MissingConfigResolver()},
        ignore_config_errors=True,
    ).resolve("HER2", sources=("local", "ncbi"), limit_per_source=2)

    assert [candidate.source for candidate in result.candidates] == ["local"]
    assert result.warnings == ["ncbi: NCBI resolver requires NCBI_EMAIL"]
