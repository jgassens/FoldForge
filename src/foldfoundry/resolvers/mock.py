"""Deterministic resolver fixtures for offline CLI stress tests."""

from foldfoundry.resolvers.base import ResolvedSequenceCandidate, SequenceResolver
from foldfoundry.resolvers.local import LocalSequenceRegistryResolver

HER2_ECD_TOY = (
    "MELAALCRWGLLLALLPPGAASTQVCTGTDMKLRLPASPETHLDMLRHLYQGCQVVQGNLELTYLPTNASLS"
    "FLQDIQEVQGYVLIAHNQVRQVPLQRLRIVRGTQLFEDNYALAVLDNGDPLNNTTPVTGASPGGLRELQLRSL"
)
HER2_FRAGMENT_TOY = "MELAALCRWGLLLALLPPGAASTQVCTGTD"
MOUSE_HER2_TOY = "MPRGSALVFLVLGLLALAGARPQVCTGTDVKLRLPASPETHLDMLRHLYQGCQVVQGNLELTYLPTNTSLS"
ZHER2_342_TOY = "VDNKFNKELRQAFYELHLPNLNEEQRNAFIQSLKDDPSQSANLLAEAKKLNDAQAPK"


class MockUniProtKBResolver:
    """Mock UniProtKB resolver with HER2-like fixtures."""

    source_name = "uniprot"

    def resolve(self, query: str, *, limit: int = 5) -> list[ResolvedSequenceCandidate]:
        """Return deterministic UniProt-like candidates."""
        if not _is_her2_query(query):
            return []
        candidates = [
            ResolvedSequenceCandidate(
                id="P04626",
                accession="P04626",
                name="Receptor tyrosine-protein kinase erbB-2 extracellular domain",
                aliases=("HER2", "ERBB2", "NEU"),
                organism="Homo sapiens",
                tax_id="9606",
                sequence=HER2_ECD_TOY,
                source=self.source_name,
                source_url="https://www.uniprot.org/uniprotkb/P04626/entry",
                reviewed=True,
                provenance={
                    "resolver": self.source_name,
                    "query": query,
                    "cross_references": ["NP_004439.2", "1N8Z_1"],
                    "fixture": True,
                },
            ),
            ResolvedSequenceCandidate(
                id="A0A999HER2",
                accession="A0A999HER2",
                name="HER2-like receptor fragment",
                aliases=("HER2",),
                organism="Homo sapiens",
                tax_id="9606",
                sequence=HER2_FRAGMENT_TOY,
                source=self.source_name,
                source_url="https://www.uniprot.org/uniprotkb/A0A999HER2/entry",
                reviewed=False,
                provenance={"resolver": self.source_name, "query": query, "fixture": True},
            ),
            ResolvedSequenceCandidate(
                id="MOUSEHER2",
                accession="MOUSEHER2",
                name="HER2-like receptor",
                aliases=("HER2",),
                organism="Mus musculus",
                tax_id="10090",
                sequence=MOUSE_HER2_TOY,
                source=self.source_name,
                source_url="https://www.uniprot.org/uniprotkb/MOUSEHER2/entry",
                reviewed=True,
                provenance={"resolver": self.source_name, "query": query, "fixture": True},
            ),
        ]
        return candidates[:limit]


class MockNcbiProteinResolver:
    """Mock NCBI Protein resolver with a RefSeq-like HER2 candidate."""

    source_name = "ncbi"

    def resolve(self, query: str, *, limit: int = 5) -> list[ResolvedSequenceCandidate]:
        """Return deterministic NCBI-like candidates."""
        if not _is_her2_query(query):
            return []
        return [
            ResolvedSequenceCandidate(
                id="NP_004439.2",
                accession="NP_004439.2",
                name="receptor tyrosine-protein kinase erbB-2 isoform a precursor",
                aliases=("HER2", "ERBB2"),
                organism="Homo sapiens",
                tax_id="9606",
                sequence=HER2_ECD_TOY,
                source=self.source_name,
                source_url="https://www.ncbi.nlm.nih.gov/protein/NP_004439.2",
                provenance={
                    "resolver": self.source_name,
                    "query": query,
                    "reference_status": "refseq_curated",
                    "cross_references": ["P04626"],
                    "fixture": True,
                },
            )
        ][:limit]


class MockRcsbResolver:
    """Mock RCSB resolver with a HER2 polymer entity-like candidate."""

    source_name = "rcsb"

    def resolve(self, query: str, *, limit: int = 5) -> list[ResolvedSequenceCandidate]:
        """Return deterministic RCSB-like candidates."""
        if not _is_her2_query(query):
            return []
        return [
            ResolvedSequenceCandidate(
                id="1N8Z_1",
                accession="1N8Z_1",
                name="Receptor tyrosine-protein kinase erbB-2",
                aliases=("HER2", "ERBB2"),
                organism="Homo sapiens",
                tax_id="9606",
                sequence=HER2_ECD_TOY,
                source=self.source_name,
                source_url="https://www.rcsb.org/structure/1N8Z",
                provenance={
                    "resolver": self.source_name,
                    "query": query,
                    "pdb_id": "1N8Z",
                    "entity_id": "1",
                    "cross_references": ["P04626", "NP_004439.2"],
                    "fixture": True,
                },
            )
        ][:limit]


def mock_resolvers() -> dict[str, SequenceResolver]:
    """Return offline resolvers for local/mock CLI tests."""
    return {
        "local": LocalSequenceRegistryResolver(),
        "uniprot": MockUniProtKBResolver(),
        "ncbi": MockNcbiProteinResolver(),
        "rcsb": MockRcsbResolver(),
    }


def auto_candidate_sequence(query: str) -> str | None:
    """Return an unverified model-assisted candidate sequence for known mock terms."""
    normalized = query.casefold()
    if "zher2" in normalized or "zher2:342" in normalized:
        return ZHER2_342_TOY
    return None


def _is_her2_query(query: str) -> bool:
    normalized = query.casefold()
    if "zher2" in normalized:
        return False
    return "p04626" in normalized or "her2" in normalized or "erbb2" in normalized
