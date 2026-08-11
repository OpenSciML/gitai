"""Provider-specific model discovery and validation."""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Iterator

from gitai.config import Provider

MODEL_ENV_VARS = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}

FALLBACK_MODELS = {
    "gemini": [
        "gemini/gemini-2.5-flash",
        "gemini/gemini-2.5-pro",
        "gemini/gemini-2.0-flash",
    ],
    "openai": [
        "openai/gpt-5",
        "openai/gpt-5-mini",
        "openai/gpt-4.1",
        "openai/gpt-4.1-mini",
    ],
    "anthropic": [
        "anthropic/claude-sonnet-4-5",
        "anthropic/claude-opus-4-1",
        "anthropic/claude-3-7-sonnet-20250219",
    ],
}

EXCLUDED_MODEL_TERMS = {
    "audio",
    "dall-e",
    "embedding",
    "image",
    "moderation",
    "realtime",
    "speech",
    "tts",
    "transcribe",
    "vision",
    "whisper",
}


def default_model(provider: Provider) -> str:
    """Return gitai's built-in default model for a provider."""

    return FALLBACK_MODELS[provider][0]


def list_chat_models(provider: Provider) -> list[str]:
    """Return known chat-capable LiteLLM model names for a provider."""

    try:
        import litellm
    except Exception:
        return FALLBACK_MODELS[provider]

    source_names = {
        "gemini": "gemini_models",
        "openai": "open_ai_chat_completion_models",
        "anthropic": "anthropic_models",
    }
    raw_models = getattr(litellm, source_names[provider], set())

    models: set[str] = set()
    for raw_model in raw_models:
        model = str(raw_model)
        if _is_excluded_model(model):
            continue
        models.add(_normalize_model(provider, model))

    preferred = [model for model in FALLBACK_MODELS[provider] if model in models]
    remaining = sorted(models - set(preferred))
    return preferred + remaining if models else FALLBACK_MODELS[provider]


def validate_provider_key(*, provider: Provider, api_key: str, model: str) -> None:
    """Validate a provider API key by making a tiny LiteLLM request."""

    try:
        from litellm import completion
    except Exception as exc:
        raise SystemExit(
            "LiteLLM is not installed. Install this package with its dependencies first."
        ) from exc

    with _temporary_provider_key(provider, api_key):
        completion(
            model=model,
            messages=[{"role": "user", "content": "Reply with ok."}],
            temperature=0,
            max_tokens=4,
            api_key=api_key,
        )


def _normalize_model(provider: Provider, model: str) -> str:
    """Normalize a LiteLLM model name for the selected provider."""

    if "/" in model:
        return model
    return f"{provider}/{model}"


def _is_excluded_model(model: str) -> bool:
    """Return whether a model is not appropriate for commit-message generation."""

    lowered = model.lower()
    return any(term in lowered for term in EXCLUDED_MODEL_TERMS)


@contextmanager
def _temporary_provider_key(provider: Provider, api_key: str) -> Iterator[None]:
    """Temporarily expose the provider key for SDKs that read env vars."""

    env_var = MODEL_ENV_VARS[provider]
    previous = os.environ.get(env_var)
    os.environ[env_var] = api_key
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop(env_var, None)
        else:
            os.environ[env_var] = previous
