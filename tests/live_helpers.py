"""Helpers for opt-in live tests."""

from collections.abc import Mapping

LIVE_TEST_ENV = "FOLDFOUNDRY_RUN_LIVE_TESTS"
PROVIDER_LIVE_TEST_ENV = "FOLDFOUNDRY_RUN_PROVIDER_TESTS"


def live_tests_enabled(environ: Mapping[str, str]) -> bool:
    """Return true when live network smoke tests are explicitly enabled."""
    return environ.get(LIVE_TEST_ENV, "").strip().lower() in {"1", "true", "yes", "on"}


def live_skip_reason() -> str:
    """Return the standard skip reason for live tests."""
    return f"set {LIVE_TEST_ENV}=1 to run live public resolver smoke tests"


def provider_live_tests_enabled(environ: Mapping[str, str]) -> bool:
    """Return true when live provider smoke tests are explicitly enabled."""
    return environ.get(PROVIDER_LIVE_TEST_ENV, "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def provider_live_skip_reason() -> str:
    """Return the standard skip reason for provider-live tests."""
    return f"set {PROVIDER_LIVE_TEST_ENV}=1 to run live provider smoke tests"
