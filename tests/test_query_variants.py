"""Tests for generic public-search query broadening."""

from foldfoundry.resolvers.query import expanded_result_limit, interleave_unique, query_variants


def test_query_variants_try_exact_then_generic_relaxed_phrases() -> None:
    variants = query_variants("modifier-target molecule")

    assert variants[:4] == [
        "modifier target molecule",
        "target molecule",
        "modifier target",
    ]


def test_query_variants_are_bounded_for_long_queries() -> None:
    variants = query_variants(
        "one two three four five six seven eight nine",
        max_variants=5,
    )

    assert variants == [
        "one two three four five six seven eight nine",
        "two three four five six seven eight nine",
        "three four five six seven eight nine",
        "four five six seven eight nine",
        "five six seven eight nine",
    ]


def test_interleave_unique_keeps_source_order_without_duplicates() -> None:
    items = interleave_unique(
        [["A", "B", "C"], ["A", "D"]],
        key=lambda value: value,
        limit=3,
    )

    assert items == ["A", "B", "D"]


def test_expanded_result_limit_is_bounded() -> None:
    assert expanded_result_limit(5, 1) == 5
    assert expanded_result_limit(5, 12) == 20
