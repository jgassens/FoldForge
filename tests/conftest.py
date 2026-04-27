"""Pytest configuration for FoldFoundry tests."""

import os

import pytest
from live_helpers import (
    live_skip_reason,
    live_tests_enabled,
    provider_live_skip_reason,
    provider_live_tests_enabled,
)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Skip live tests unless the explicit environment gate is enabled."""
    skip_live = pytest.mark.skip(reason=live_skip_reason())
    skip_provider_live = pytest.mark.skip(reason=provider_live_skip_reason())
    for item in items:
        if "live" in item.keywords and not live_tests_enabled(os.environ):
            item.add_marker(skip_live)
        if "provider_live" in item.keywords and not provider_live_tests_enabled(os.environ):
            item.add_marker(skip_provider_live)
