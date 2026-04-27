"""Tests for mocked RCSB sequence resolution."""

import urllib.error
from typing import Any

import foldfoundry.resolvers.rcsb as rcsb_module
from foldfoundry.resolvers.rcsb import RcsbResolver


def test_rcsb_resolver_returns_structured_candidates(monkeypatch) -> None:
    def fake_post_json(url: str, payload: dict[str, Any]) -> dict[str, Any]:
        assert payload["return_type"] == "polymer_entity"
        assert payload["query"]["service"] == "full_text"
        return {"result_set": [{"identifier": "1ABC_1", "score": 0.98}]}

    def fake_get_json(url: str) -> dict[str, Any]:
        assert url.endswith("/1ABC/1")
        return {
            "entity_poly": {"pdbx_seq_one_letter_code_can": "MKT"},
            "rcsb_polymer_entity": {"pdbx_description": "Example protein"},
        }

    monkeypatch.setattr(rcsb_module, "_post_json", fake_post_json)
    monkeypatch.setattr(rcsb_module, "_get_json", fake_get_json)

    candidates = RcsbResolver().resolve("example protein", limit=1)

    assert candidates[0].id == "1ABC_1"
    assert candidates[0].name == "Example protein"
    assert candidates[0].sequence == "MKT"
    assert candidates[0].source == "rcsb"


def test_rcsb_resolver_relaxes_extra_query_terms(monkeypatch) -> None:
    requested_values: list[str] = []

    def fake_post_json(url: str, payload: dict[str, Any]) -> dict[str, Any]:
        value = payload["query"]["parameters"]["value"]
        requested_values.append(value)
        if value == "target molecule":
            return {"result_set": [{"identifier": "1TAR_1", "score": 0.91}]}
        return {"result_set": []}

    def fake_get_json(url: str) -> dict[str, Any]:
        assert url.endswith("/1TAR/1")
        return {
            "entity_poly": {"pdbx_seq_one_letter_code_can": "QVQLV"},
            "rcsb_polymer_entity": {"pdbx_description": "Target-binding scaffold"},
        }

    monkeypatch.setattr(rcsb_module, "_post_json", fake_post_json)
    monkeypatch.setattr(rcsb_module, "_get_json", fake_get_json)

    candidates = RcsbResolver().resolve("modifier target molecule", limit=1)

    assert requested_values == [
        "modifier target molecule",
        "target molecule",
        "modifier target",
    ]
    assert candidates[0].id == "1TAR_1"
    assert candidates[0].name == "Target-binding scaffold"
    assert candidates[0].provenance["query"] == "modifier target molecule"
    assert candidates[0].provenance["query_variant"] == "target molecule"


def test_rcsb_resolver_skips_missing_polymer_entities(monkeypatch) -> None:
    def fake_post_json(url: str, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "result_set": [
                {"identifier": "1BAD_1", "score": 0.99},
                {"identifier": "1OKA_1", "score": 0.88},
            ]
        }

    def fake_get_json(url: str) -> dict[str, Any]:
        if url.endswith("/1BAD/1"):
            raise urllib.error.HTTPError(
                url,
                404,
                "Not Found",
                hdrs=None,
                fp=None,
            )
        return {
            "entity_poly": {"pdbx_seq_one_letter_code_can": "MKT"},
            "rcsb_polymer_entity": {"pdbx_description": "Good protein"},
        }

    monkeypatch.setattr(rcsb_module, "_post_json", fake_post_json)
    monkeypatch.setattr(rcsb_module, "_get_json", fake_get_json)

    candidates = RcsbResolver().resolve("example protein", limit=2)

    assert [candidate.id for candidate in candidates] == ["1OKA_1"]


def test_rcsb_resolver_skips_invalid_amino_acid_sequences(monkeypatch) -> None:
    def fake_post_json(url: str, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "result_set": [
                {"identifier": "1RNA_1", "score": 0.99},
                {"identifier": "1PRO_1", "score": 0.88},
            ]
        }

    def fake_get_json(url: str) -> dict[str, Any]:
        sequence = "MAU" if url.endswith("/1RNA/1") else "MKT"
        return {
            "entity_poly": {"pdbx_seq_one_letter_code_can": sequence},
            "rcsb_polymer_entity": {"pdbx_description": "Candidate polymer"},
        }

    monkeypatch.setattr(rcsb_module, "_post_json", fake_post_json)
    monkeypatch.setattr(rcsb_module, "_get_json", fake_get_json)

    candidates = RcsbResolver().resolve("example protein", limit=2)

    assert [candidate.id for candidate in candidates] == ["1PRO_1"]


def test_rcsb_resolver_treats_empty_search_response_as_no_hits(monkeypatch) -> None:
    class EmptyResponse:
        def __enter__(self) -> "EmptyResponse":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return b""

    def fake_urlopen(*args: object, **kwargs: object) -> EmptyResponse:
        return EmptyResponse()

    monkeypatch.setattr(rcsb_module.urllib.request, "urlopen", fake_urlopen)

    candidates = RcsbResolver().resolve("qbeta coat protein fused", limit=1)

    assert candidates == []
