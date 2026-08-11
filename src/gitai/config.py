"""User configuration for gitai."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Literal, TypedDict

Provider = Literal["gemini", "openai", "anthropic"]

CONFIG_DIR = Path.home() / ".gitai"
CONFIG_PATH = CONFIG_DIR / "config.json"


class ProviderConfig(TypedDict, total=False):
    """Stored configuration for one provider."""

    api_key: str
    model: str


class GitAIConfig(TypedDict, total=False):
    """Stored gitai user configuration."""

    default_provider: Provider
    providers: dict[str, ProviderConfig]


def load_config(path: Path = CONFIG_PATH) -> GitAIConfig:
    """Load the user configuration file."""

    if not path.exists():
        return {}

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Invalid gitai config file: {path}") from exc

    if not isinstance(data, dict):
        raise SystemExit(f"Invalid gitai config file: {path}")

    return data


def save_config(config: GitAIConfig, path: Path = CONFIG_PATH) -> Path:
    """Write the user configuration file with restricted permissions."""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(config, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def save_provider_config(
    *,
    provider: Provider,
    api_key: str,
    model: str | None = None,
    path: Path = CONFIG_PATH,
) -> Path:
    """Store credentials and optional defaults for a provider."""

    config = load_config(path)
    providers = config.setdefault("providers", {})
    provider_config: dict[str, Any] = {"api_key": api_key}
    if model:
        provider_config["model"] = model
    providers[provider] = provider_config
    config["default_provider"] = provider
    return save_config(config, path)


def get_configured_api_key(provider: Provider) -> str | None:
    """Return a saved API key for a provider."""

    provider_config = load_config().get("providers", {}).get(provider, {})
    api_key = provider_config.get("api_key")
    if api_key:
        return api_key
    return None


def get_configured_model(provider: Provider) -> str | None:
    """Return a saved default model for a provider."""

    provider_config = load_config().get("providers", {}).get(provider, {})
    model = provider_config.get("model")
    if model:
        return model
    return None
