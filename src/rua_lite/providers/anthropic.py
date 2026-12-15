"""Anthropic Messages API streaming client (no vendor SDK)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from ..redact import redact
from ..types import ProviderError
from ._http import post_sse
from .base import BaseProvider, ChatRequest, StreamEvent, Usage


def _finish_reason(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    if text == "max_tokens":
        return "length"
    if text in {"end_turn", "stop_sequence"}:
        return "stop"
    return text


class AnthropicProvider(BaseProvider):
    supports_images = True

    def __init__(
        self,
        model: str,
        *,
        base_url: str = "https://api.anthropic.com/v1",
        api_key: str | None = None,
        timeout_s: float = 120.0,
    ) -> None:
        self.model = model
        self.name = f"anthropic:{model}"
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.timeout_s = timeout_s

    def _headers(self) -> dict[str, str]:
        headers = {"anthropic-version": "2023-06-01"}
        if self._api_key:
            headers["x-api-key"] = self._api_key
        return headers

    def _payload(self, request: ChatRequest) -> dict[str, Any]:
        messages: list[dict[str, Any]] = []
        for message in request.messages:
            if message.images:
                blocks: list[dict[str, Any]] = []
                for image in message.images:
                    blocks.append(
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": image.mime,
                                "data": image.base64,
                            },
                        }
                    )
                if message.text:
                    blocks.append({"type": "text", "text": message.text})
                content: Any = blocks
            else:
                content = message.text
            messages.append({"role": message.role, "content": content})
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": request.max_tokens,
            "messages": messages,
            "stream": True,
        }
        if request.system:
            payload["system"] = request.system
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        return payload

    def stream(self, request: ChatRequest) -> Iterator[StreamEvent]:
        secrets = (self._api_key,) if self._api_key else ()
        input_tokens: int | None = None
        output_tokens: int | None = None
        finish_reason: str | None = None
        for event in post_sse(
            f"{self.base_url}/messages",
            self._payload(request),
            self._headers(),
            provider="anthropic",
            timeout_s=self.timeout_s,
            secrets=secrets,
        ):
            kind = event.get("type")
            if kind == "error":
                error = event.get("error")
                if isinstance(error, dict):
                    message = error.get("message") or error.get("type") or str(error)
                else:
                    message = str(error)
                raise ProviderError(f"anthropic error: {redact(str(message)[:600], secrets)}")
            if kind == "message_start":
                message = event.get("message")
                usage = message.get("usage") if isinstance(message, dict) else None
                if isinstance(usage, dict):
                    input_tokens = _int(usage.get("input_tokens"))
                    output_tokens = _int(usage.get("output_tokens"))
            elif kind == "content_block_delta":
                delta = event.get("delta")
                if isinstance(delta, dict) and delta.get("type") == "text_delta":
                    text = delta.get("text")
                    if isinstance(text, str) and text:
                        yield StreamEvent(text=text)
            elif kind == "message_delta":
                delta = event.get("delta")
                if isinstance(delta, dict):
                    finish_reason = _finish_reason(delta.get("stop_reason")) or finish_reason
                usage = event.get("usage")
                if isinstance(usage, dict):
                    output_tokens = _int(usage.get("output_tokens")) or output_tokens
            elif kind == "message_stop":
                break
        if input_tokens is not None or output_tokens is not None or finish_reason:
            total = None
            if input_tokens is not None and output_tokens is not None:
                total = input_tokens + output_tokens
            yield StreamEvent(
                usage=Usage(input_tokens=input_tokens, output_tokens=output_tokens, total_tokens=total),
                finish_reason=finish_reason,
            )


def _int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


__all__ = ["AnthropicProvider"]
