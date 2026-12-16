"""Provider construction from a ``vendor:model`` string.

Every provider is a thin streaming HTTP client built on the standard library.
Keys are read from environment variables at construction time, handed only to
the corresponding adapter, and never written to disk by OpenSkyRUA.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import urlparse

from ..types import ProviderError
from .anthropic import AnthropicProvider
from .base import BaseProvider, ChatMessage, ChatProvider, ChatRequest, StreamEvent, Usage
from .demo import DemoProvider
from .gemini import GeminiProvider
from .openai_compatible import OpenAICompatibleProvider


@dataclass(frozen=True)
class ProviderInfo:
    name: str
    label: str
    env_keys: tuple[str, ...]
    requires_key: bool
    default_base_url: str | None
    local: bool = False


INFOS: dict[str, ProviderInfo] = {
    "openai": ProviderInfo(
        "openai", "OpenAI Chat Completions", ("OPENAI_API_KEY",), True, "https://api.openai.com/v1"
    ),
    "openrouter": ProviderInfo(
        "openrouter", "OpenRouter", ("OPENROUTER_API_KEY",), True, "https://openrouter.ai/api/v1"
    ),
    "deepseek": ProviderInfo(
        "deepseek", "DeepSeek", ("DEEPSEEK_API_KEY",), True, "https://api.deepseek.com"
    ),
    "anthropic": ProviderInfo(
        "anthropic", "Anthropic Messages", ("ANTHROPIC_API_KEY",), True, "https://api.anthropic.com/v1"
    ),
    "gemini": ProviderInfo(
        "gemini",
        "Google Gemini",
        ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        True,
        "https://generativelanguage.googleapis.com/v1beta",
    ),
    "ollama": ProviderInfo(
        "ollama", "Ollama (OpenAI-compatible)", ("OLLAMA_API_KEY",), False,
        "http://127.0.0.1:11434/v1", local=True,
    ),
    "lmstudio": ProviderInfo(
        "lmstudio", "LM Studio (OpenAI-compatible)", ("LMSTUDIO_API_KEY",), False,
        "http://127.0.0.1:1234/v1", local=True,
    ),
    "vllm": ProviderInfo(
        "vllm", "vLLM (OpenAI-compatible)", ("VLLM_API_KEY",), False,
        "http://127.0.0.1:8000/v1", local=True,
    ),
    "openai-compatible": ProviderInfo(
        "openai-compatible",
        "Any OpenAI-compatible server",
        # Deliberately do not fall back to OPENAI_API_KEY here: that key must
        # not be sent to an arbitrary custom base URL by accident. Use
        # RUA_LITE_API_KEY or --api-key-env NAME.
        ("RUA_LITE_API_KEY",),
        False,
        None,
    ),
    "demo": ProviderInfo("demo", "Offline demo planner", (), False, None, local=True),
}

ALIASES: dict[str, str] = {
    "openai_compatible": "openai-compatible",
    "openai-compat": "openai-compatible",
    "openrouter": "openrouter",
    "open-router": "openrouter",
    "lm-studio": "lmstudio",
    "lm_studio": "lmstudio",
    "google": "gemini",
    "fake": "demo",
}

PROVIDER_NAMES: tuple[str, ...] = tuple(INFOS)

# The public display name of DeepSeek's Flash model is not necessarily the
# API model id.  Accept the display name so `deepseek:DeepSeek-V4.1-Flash`
# works, while still sending the API id on the wire.
DEEPSEEK_MODEL_ALIASES: dict[str, str] = {
    "deepseek-v4.1-flash": "deepseek-flash",
    "deepseek-v4-1-flash": "deepseek-flash",
    "deepseek v4.1 flash": "deepseek-flash",
    "deepseek v4-1 flash": "deepseek-flash",
    "deepseek flash": "deepseek-flash",
    "deepseek_flash": "deepseek-flash",
    "deepseek-flash": "deepseek-flash",
}


def parse_provider_spec(spec: str) -> tuple[str, str]:
    """Return ``(vendor, model)`` from ``vendor:model``.

    ``demo`` is accepted as a shorthand for ``demo:auto``.
    """
    raw = (spec or "").strip()
    if not raw:
        raise ProviderError("provider string is empty; use vendor:model, for example openai:gpt-4.1-mini")
    if ":" not in raw:
        bare = raw.lower().replace("_", "-")
        if ALIASES.get(bare, bare) == "demo":
            return "demo", "auto"
        raise ProviderError(f"provider string {raw!r} must look like vendor:model")
    vendor, model = raw.split(":", 1)
    vendor = vendor.strip().lower().replace("_", "-")
    vendor = ALIASES.get(vendor, vendor)
    model = model.strip()
    if not vendor:
        raise ProviderError(f"provider string {raw!r} has no vendor")
    if not model:
        if vendor == "demo":
            model = "auto"
        else:
            raise ProviderError(f"provider string {raw!r} has no model")
    if vendor not in INFOS:
        choices = ", ".join(name for name in PROVIDER_NAMES if name != "demo")
        raise ProviderError(f"unknown provider {vendor!r}; supported: {choices}, demo")
    if vendor == "deepseek":
        alias = model.lower().strip()
        model = DEEPSEEK_MODEL_ALIASES.get(alias, model)
    return vendor, model


def _picked_key(info: ProviderInfo, api_key_env: str | None) -> tuple[str | None, str | None]:
    if api_key_env:
        value = os.environ.get(api_key_env)
        if value is None or not value.strip():
            raise ProviderError(f"environment variable {api_key_env} is not set")
        return value.strip(), api_key_env
    for name in info.env_keys:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip(), name
    if info.requires_key:
        expected = " or ".join(info.env_keys)
        raise ProviderError(
            f"no API key found for {info.name}; set {expected} in the environment "
            "(or pass --api-key-env NAME for a key stored under another variable)"
        )
    return None, None


def _validate_base_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ProviderError(f"base URL {url!r} must start with http:// or https://")
    return url.rstrip("/")


def build_provider(
    spec: str,
    *,
    base_url: str | None = None,
    api_key_env: str | None = None,
    timeout_s: float = 120.0,
) -> ChatProvider:
    """Build a provider from a ``vendor:model`` string.

    Keys are read from the process environment at call time.
    """
    vendor, model = parse_provider_spec(spec)
    info = INFOS[vendor]
    if vendor == "demo":
        return DemoProvider(model)
    key, _key_env = _picked_key(info, api_key_env)
    resolved = (base_url or "").strip() or None
    if vendor == "openai-compatible" and resolved is None:
        resolved = (os.environ.get("RUA_LITE_BASE_URL") or "").strip() or None
    if resolved is None and vendor != "openai-compatible":
        resolved = info.default_base_url
    if resolved is None:
        raise ProviderError(
            "an OpenAI-compatible provider needs a base URL; pass --base-url or set RUA_LITE_BASE_URL"
        )
    resolved = _validate_base_url(resolved)

    if vendor in {"openai", "openrouter", "deepseek", "ollama", "lmstudio", "vllm", "openai-compatible"}:
        extra = {"X-Title": "OpenSkyRUA"} if vendor == "openrouter" else None
        return OpenAICompatibleProvider(
            model,
            vendor=vendor,
            base_url=resolved,
            api_key=key,
            timeout_s=timeout_s,
            extra_headers=extra,
        )
    if vendor == "anthropic":
        return AnthropicProvider(model, base_url=resolved, api_key=key, timeout_s=timeout_s)
    if vendor == "gemini":
        return GeminiProvider(model, base_url=resolved, api_key=key, timeout_s=timeout_s)
    raise ProviderError(f"provider {vendor!r} is not implemented")  # pragma: no cover


def provider_rows() -> list[ProviderInfo]:
    """Provider metadata for help and doctor output."""
    return [INFOS[name] for name in PROVIDER_NAMES]


__all__ = [
    "ALIASES",
    "BaseProvider",
    "ChatMessage",
    "ChatProvider",
    "ChatRequest",
    "DEEPSEEK_MODEL_ALIASES",
    "INFOS",
    "PROVIDER_NAMES",
    "ProviderInfo",
    "StreamEvent",
    "Usage",
    "build_provider",
    "parse_provider_spec",
    "provider_rows",
]
