"""Local configuration loading helpers."""

import os
from pathlib import Path

DEEPSEEK_KEY_NAMES = ("DEEPSEEK_API_KEY", "DeepSeek_API")
OPENAI_KEY_NAMES = ("OPENAI_API_KEY", "OpenAI_API")
DEEPSEEK_MODEL_NAMES = ("DEEPSEEK_MODEL",)
OPENAI_MODEL_NAMES = ("OPENAI_MODEL",)
NCBI_TOOL_NAMES = ("NCBI_TOOL",)
NCBI_EMAIL_NAMES = ("NCBI_EMAIL",)
NCBI_API_KEY_NAMES = ("NCBI_API_KEY",)


def load_local_env(path: Path = Path(".env")) -> dict[str, str]:
    """Load simple KEY=VALUE pairs from a local .env file."""
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = _strip_quotes(value.strip())
    return values


def provider_api_key(provider: str, *, env_path: Path = Path(".env")) -> str | None:
    """Return a provider API key, preferring process environment over .env."""
    names = _key_names(provider)
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    local_env = load_local_env(env_path)
    for name in names:
        value = local_env.get(name)
        if value:
            return value
    return None


def provider_setup_message(provider: str) -> str:
    """Return a clear setup message without exposing secret values."""
    names = " or ".join(provider_key_names(provider))
    return f"{provider} provider requires {names}"


def provider_key_names(provider: str) -> tuple[str, ...]:
    """Return accepted API key variable names for a provider."""
    return _key_names(provider)


def provider_model(
    provider: str,
    *,
    default: str,
    env_path: Path = Path(".env"),
) -> str:
    """Return a configured provider model, preferring environment over .env."""
    names = _model_names(provider)
    return local_config_value(names, env_path=env_path) or default


def local_config_value(names: tuple[str, ...], *, env_path: Path = Path(".env")) -> str | None:
    """Return a config value, preferring process environment over .env."""
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    local_env = load_local_env(env_path)
    for name in names:
        value = local_env.get(name)
        if value:
            return value
    return None


def _key_names(provider: str) -> tuple[str, ...]:
    normalized = provider.lower()
    if normalized in {"deepseek", "deep_seek"}:
        return DEEPSEEK_KEY_NAMES
    if normalized in {"openai", "gpt_nano", "gpt-nano"}:
        return OPENAI_KEY_NAMES
    raise ValueError(f"unsupported provider {provider!r}")


def _model_names(provider: str) -> tuple[str, ...]:
    normalized = provider.lower()
    if normalized in {"deepseek", "deep_seek"}:
        return DEEPSEEK_MODEL_NAMES
    if normalized in {"openai", "gpt_nano", "gpt-nano"}:
        return OPENAI_MODEL_NAMES
    raise ValueError(f"unsupported provider {provider!r}")


def _strip_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value
