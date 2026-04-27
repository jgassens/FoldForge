"""Tests for local secret configuration loading."""

from pathlib import Path

from foldfoundry.config import (
    load_local_env,
    provider_api_key,
    provider_model,
    provider_setup_message,
)


def test_load_local_env_reads_mixed_case_keys_without_logging_values(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("DeepSeek_API='deep-secret'\nOpenAI_API=open-secret\n", encoding="utf-8")

    values = load_local_env(env)

    assert values == {"DeepSeek_API": "deep-secret", "OpenAI_API": "open-secret"}


def test_provider_api_key_prefers_environment(monkeypatch, tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("OpenAI_API=file-secret\n", encoding="utf-8")
    monkeypatch.setenv("OPENAI_API_KEY", "env-secret")

    assert provider_api_key("openai", env_path=env) == "env-secret"


def test_provider_api_key_supports_canonical_and_mixed_case_aliases(
    monkeypatch,
    tmp_path: Path,
) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "DeepSeek_API=deep-mixed\nOPENAI_API_KEY=open-canonical\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("DeepSeek_API", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OpenAI_API", raising=False)

    assert provider_api_key("deepseek", env_path=env) == "deep-mixed"
    assert provider_api_key("gpt_nano", env_path=env) == "open-canonical"


def test_provider_model_prefers_environment_over_local_env(
    monkeypatch,
    tmp_path: Path,
) -> None:
    env = tmp_path / ".env"
    env.write_text("OPENAI_MODEL=file-model\nDEEPSEEK_MODEL=file-deepseek\n", encoding="utf-8")
    monkeypatch.setenv("OPENAI_MODEL", "env-model")
    monkeypatch.delenv("DEEPSEEK_MODEL", raising=False)

    assert provider_model("openai", default="default-model", env_path=env) == "env-model"
    assert provider_model("deepseek", default="default-model", env_path=env) == "file-deepseek"


def test_provider_model_uses_default_when_unset(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("OPENAI_MODEL", raising=False)

    assert provider_model("openai", default="gpt-5.4-nano", env_path=tmp_path / ".env") == (
        "gpt-5.4-nano"
    )


def test_provider_setup_message_names_keys_not_values() -> None:
    message = provider_setup_message("deepseek")

    assert "DEEPSEEK_API_KEY" in message
    assert "DeepSeek_API" in message
    assert "secret" not in message.lower()
