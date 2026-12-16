"""Small, dependency-free secret redaction helpers.

Keys are read from the environment by provider adapters and are never written
to disk by OpenSkyRUA.  As a second line of defence this module scrubs common
credential shapes (and any known key values) out of messages that end up in
logs or terminal errors.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from typing import Any

REDACTED = "[REDACTED]"

_SECRET_ENV_NAMES = (
    "OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "DEEPSEEK_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "RUA_LITE_API_KEY",
    "OLLAMA_API_KEY",
    "LMSTUDIO_API_KEY",
    "VLLM_API_KEY",
)

_PATTERNS = (
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"x-goog-api-key\s*[:=]\s*[A-Za-z0-9._\-]+", re.I),
)


def env_secrets() -> list[str]:
    """Values currently present in known provider-key environment variables."""
    values: list[str] = []
    for name in _SECRET_ENV_NAMES:
        value = os.environ.get(name)
        if value and len(value) >= 4:
            values.append(value)
    return values


def redact(text: str, secrets: Iterable[str] = ()) -> str:
    """Replace known key values and common key shapes with ``[REDACTED]``."""
    if not isinstance(text, str):
        text = str(text)
    for secret in secrets:
        if secret and len(secret) >= 4:
            text = text.replace(secret, REDACTED)
    for pattern in _PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


def scrub(value: Any, secrets: Iterable[str] = ()) -> Any:
    """Recursively redact strings in a JSON-like value."""
    if isinstance(value, str):
        return redact(value, secrets)
    if isinstance(value, list):
        return [scrub(item, secrets) for item in value]
    if isinstance(value, tuple):
        return [scrub(item, secrets) for item in value]
    if isinstance(value, dict):
        return {key: scrub(item, secrets) for key, item in value.items()}
    return value


__all__ = ["REDACTED", "env_secrets", "redact", "scrub"]
