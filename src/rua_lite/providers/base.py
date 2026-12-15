"""Provider-facing request and stream types."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

from ..types import Image


@dataclass(frozen=True)
class ChatMessage:
    role: str
    text: str
    images: tuple[Image, ...] = ()

    def __post_init__(self) -> None:
        if self.role not in {"user", "assistant"}:
            raise ValueError("ChatMessage.role must be 'user' or 'assistant'")
        if not isinstance(self.text, str):
            raise TypeError("ChatMessage.text must be a string")


@dataclass(frozen=True)
class ChatRequest:
    system: str
    messages: tuple[ChatMessage, ...]
    max_tokens: int = 512
    temperature: float | None = None


@dataclass
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None

    def merge(self, other: Usage | None) -> Usage:
        if other is None:
            return self
        if other.input_tokens is not None:
            self.input_tokens = other.input_tokens
        if other.output_tokens is not None:
            self.output_tokens = other.output_tokens
        if other.total_tokens is not None:
            self.total_tokens = other.total_tokens
        elif self.input_tokens is not None and self.output_tokens is not None:
            self.total_tokens = self.input_tokens + self.output_tokens
        return self

    def add(self, other: Usage | None) -> Usage:
        if other is None:
            return self
        for name in ("input_tokens", "output_tokens", "total_tokens"):
            mine = getattr(self, name)
            theirs = getattr(other, name)
            if theirs is not None:
                setattr(self, name, (mine or 0) + theirs)
        return self

    def to_dict(self) -> dict[str, int | None]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
        }


@dataclass(frozen=True)
class StreamEvent:
    text: str = ""
    usage: Usage | None = None
    # Provider finish reason; normalised to "length" for output-token
    # truncation, "stop" for a normal end, or left as the provider's own value.
    finish_reason: str | None = None


class ChatProvider(Protocol):
    """A streaming chat model adapter."""

    name: str
    supports_images: bool

    def stream(self, request: ChatRequest) -> Iterator[StreamEvent]:
        ...  # pragma: no cover

    def close(self) -> None:
        ...  # pragma: no cover


class BaseProvider:
    name = "provider"
    supports_images = True

    def close(self) -> None:  # pragma: no cover - trivial default
        return None


__all__ = ["BaseProvider", "ChatMessage", "ChatProvider", "ChatRequest", "StreamEvent", "Usage"]
