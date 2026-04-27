"""Tests for opt-in live test gating."""

from live_helpers import (
    LIVE_TEST_ENV,
    PROVIDER_LIVE_TEST_ENV,
    live_skip_reason,
    live_tests_enabled,
    provider_live_skip_reason,
    provider_live_tests_enabled,
)


def test_live_tests_disabled_without_env() -> None:
    assert live_tests_enabled({}) is False


def test_live_tests_enabled_by_explicit_truthy_env() -> None:
    assert live_tests_enabled({LIVE_TEST_ENV: "1"}) is True
    assert live_tests_enabled({LIVE_TEST_ENV: "true"}) is True
    assert live_tests_enabled({LIVE_TEST_ENV: "YES"}) is True


def test_live_tests_ignore_non_truthy_env() -> None:
    assert live_tests_enabled({LIVE_TEST_ENV: "0"}) is False
    assert live_tests_enabled({LIVE_TEST_ENV: "false"}) is False
    assert live_tests_enabled({LIVE_TEST_ENV: ""}) is False


def test_live_skip_reason_names_gate() -> None:
    assert LIVE_TEST_ENV in live_skip_reason()


def test_provider_live_tests_disabled_without_env() -> None:
    assert provider_live_tests_enabled({}) is False


def test_provider_live_tests_enabled_by_explicit_truthy_env() -> None:
    assert provider_live_tests_enabled({PROVIDER_LIVE_TEST_ENV: "1"}) is True
    assert provider_live_tests_enabled({PROVIDER_LIVE_TEST_ENV: "true"}) is True
    assert provider_live_tests_enabled({PROVIDER_LIVE_TEST_ENV: "YES"}) is True


def test_provider_live_tests_ignore_non_truthy_env() -> None:
    assert provider_live_tests_enabled({PROVIDER_LIVE_TEST_ENV: "0"}) is False
    assert provider_live_tests_enabled({PROVIDER_LIVE_TEST_ENV: "false"}) is False
    assert provider_live_tests_enabled({PROVIDER_LIVE_TEST_ENV: ""}) is False


def test_provider_live_skip_reason_names_gate() -> None:
    assert PROVIDER_LIVE_TEST_ENV in provider_live_skip_reason()
