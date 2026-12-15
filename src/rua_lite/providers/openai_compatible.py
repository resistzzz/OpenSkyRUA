"""OpenAI-compatible Chat Completions streaming (OpenAI, OpenRouter, local servers)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from ..redact import redact
from ..types import ProviderError
from ._http import post_sse
from .base import BaseProvider, ChatRequest, StreamEvent, Usage


def _number(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                text = part.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return ""


def _finish_reason(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    if text in {"length", "max_tokens", "max_output_tokens"}:
        return "length"
    if text in {"stop", "end_turn", "eos", "stop_sequence"}:
        return "stop"
    return text


class OpenAICompatibleProvider(BaseProvider):
    """One thin HTTP client for every ``/chat/completions`` endpoint."""

    supports_images = True

    def __init__(
        self,
        model: str,
        *,
        vendor: str,
        base_url: str,
        api_key: str | None = None,
        timeout_s: float = 120.0,
        extra_headers: Mapping[str, str] | None = None,
    ) -> None:
        self.model = model
        self.vendor = vendor
        self.name = f"{vendor}:{model}"
        self._api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self._extra_headers = dict(extra_headers or {})

    def _headers(self) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        headers.update(self._extra_headers)
        return headers

    def _payload(self, request: ChatRequest) -> dict[str, Any]:
        messages: list[dict[str, Any]] = []
        for message in request.messages:
            if message.images:
                parts: list[dict[str, Any]] = []
                if message.text:
                    parts.append({"type": "text", "text": message.text})
                for image in message.images:
                    parts.append({"type": "image_url", "image_url": {"url": image.data_url}})
                content: Any = parts
            else:
                content = message.text
            messages.append({"role": message.role, "content": content})
        if request.system:
            messages.insert(0, {"role": "system", "content": request.system})

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": True,
        }
        # OpenAI's reasoning-era Chat Completions endpoint expects
        # max_completion_tokens.  Every other compatible server in this
        # provider family uses max_tokens.
        if self.vendor == "openai":
            payload["max_completion_tokens"] = request.max_tokens
        else:
            payload["max_tokens"] = request.max_tokens
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if self.vendor in {"openai", "openrouter"}:
            payload["stream_options"] = {"include_usage": True}
        return payload

    def stream(self, request: ChatRequest) -> Iterator[StreamEvent]:
        if not self.base_url:
            raise ProviderError(f"{self.vendor} has no base URL configured")
        url = f"{self.base_url}/chat/completions"
        secrets = (self._api_key,) if self._api_key else ()
        for event in post_sse(
            url,
            self._payload(request),
            self._headers(),
            provider=self.vendor,
            timeout_s=self.timeout_s,
            secrets=secrets,
        ):
            if "error" in event:
                error = event["error"]
                if isinstance(error, dict):
                    message = error.get("message") or str(error)
                else:
                    message = str(error)
                raise ProviderError(f"{self.vendor} error: {redact(str(message)[:600], secrets)}")
            usage_obj: Usage | None = None
            usage = event.get("usage")
            if isinstance(usage, dict):
                usage_obj = Usage(
                    input_tokens=_number(usage.get("prompt_tokens")),
                    output_tokens=_number(usage.get("completion_tokens")),
                    total_tokens=_number(usage.get("total_tokens")),
                )
            text = ""
            finish: str | None = None
            choices = event.get("choices")
            if isinstance(choices, list):
                for choice in choices:
                    if not isinstance(choice, dict):
                        continue
                    delta = choice.get("delta")
                    if isinstance(delta, dict):
                        text += _content_text(delta.get("content"))
                    reason = _finish_reason(choice.get("finish_reason"))
                    if reason:
                        finish = reason
            if text or usage_obj is not None or finish:
                yield StreamEvent(text=text, usage=usage_obj, finish_reason=finish)


__all__ = ["OpenAICompatibleProvider"]
