"""Query normalization and broadening helpers for sequence resolvers."""

import re
from collections.abc import Callable, Iterable


def query_variants(query: str, *, min_terms: int = 2, max_variants: int = 12) -> list[str]:
    """Return normalized exact and relaxed query variants."""
    normalized = normalize_query(query)
    if not normalized:
        return []
    tokens = normalized.split()
    variants = [normalized]
    if len(tokens) < min_terms:
        return _dedupe_strings(variants)

    for start in range(1, len(tokens) - min_terms + 1):
        variants.append(" ".join(tokens[start:]))

    for end in range(len(tokens) - 1, min_terms - 1, -1):
        variants.append(" ".join(tokens[:end]))

    for size in range(len(tokens) - 2, min_terms - 1, -1):
        for start in range(1, len(tokens) - size):
            variants.append(" ".join(tokens[start : start + size]))

    return _dedupe_strings(variants)[:max_variants]


def normalize_query(query: str) -> str:
    """Normalize punctuation and spacing without changing biological meaning."""
    normalized = re.sub(r"[-_]+", " ", query)
    return re.sub(r"\s+", " ", normalized).strip(" ,.;:")


def interleave_unique[T](
    buckets: Iterable[Iterable[T]],
    *,
    key: Callable[[T], object],
    limit: int,
) -> list[T]:
    """Interleave result buckets while deduplicating by a stable key."""
    bucket_lists = [list(bucket) for bucket in buckets]
    results: list[T] = []
    seen: set[object] = set()
    max_len = max((len(bucket) for bucket in bucket_lists), default=0)
    for index in range(max_len):
        for bucket in bucket_lists:
            if index >= len(bucket):
                continue
            item = bucket[index]
            item_key = key(item)
            if item_key in seen:
                continue
            seen.add(item_key)
            results.append(item)
            if len(results) >= limit:
                return results
    return results


def expanded_result_limit(limit: int, variant_count: int, *, multiplier_cap: int = 4) -> int:
    """Return a bounded result cap for broadened source searches."""
    if limit < 1:
        return 1
    multiplier = min(max(variant_count, 1), multiplier_cap)
    return limit * multiplier


def _dedupe_strings(values: Iterable[str]) -> list[str]:
    deduped: list[str] = []
    seen: set[str] = set()
    for value in values:
        key = str(value).casefold()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(str(value))
    return deduped
