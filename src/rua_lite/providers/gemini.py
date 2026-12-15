"""Google Gemini generateContent streaming client (no vendor SDK)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from urllib.parse import quote

from ..redact import redact
from ..types import ProviderError
from ._http import post_sse
from .base import BaseProvider, ChatRequest, StreamEvent, Usage


def _finish_reason(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    if text == "MAX_TOKENS":
        return "length"
    if text == "STOP":
        return "stop"
    return text


def _int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


class GeminiProvider(BaseProvider):
    supports_images = True

    def __init__(
        self,
        model: str,
        *,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        api_key: str | None = None,
        timeout_s: float = 120.0,
    ) -> None:
        self.model = model
        self.name = f"gemini:{model}"
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.timeout_s = timeout_s

    def _headers(self) -> dict[str, str]:
        headers = {"x-goog-api-key": self._api_key} if self._api_key else {}
        return headers

    def _payload(self, request: ChatRequest) -> dict[str, Any]:
        contents: list[dict[str, Any]] = []
        for message in request.messages:
            role = "model" if message.role == "assistant" else "user"
            parts: list[dict[str, Any]] = []
            if message.text:
                parts.append({"text": message.text})
            for image in message.images:
                parts.append({"inlineData": {"mimeType": image.mime, "data": image.base64}})
            if parts:
                contents.append({"role": role, "parts": parts})
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"maxOutputTokens": request.max_tokens},
        }
        if request.system:
            payload["systemInstruction"] = {"parts": [{"text": request.system}]}
        if request.temperature is not None:
            payload["generationConfig"]["temperature"] = request.temperature
        return payload

    def stream(self, request: ChatRequest) -> Iterator[StreamEvent]:
        model = self.model[7:] if self.model.startswith("models/") else self.model
        url = f"{self.base_url}/models/{quote(model, safe='')}:streamGenerateContent?alt=sse"
        secrets = (self._api_key,) if self._api_key else ()
        usage = Usage()
        finish_reason: str | None = None
        blocked: str | None = None
        for event in post_sse(
            url,
            self._payload(request),
            self._headers(),
            provider="gemini",
            timeout_s=self.timeout_s,
            secrets=secrets,
        ):
            if "error" in event:
                error = event["error"]
                if isinstance(error, dict):
                    message = error.get("message") or error.get("status") or str(error)
                else:
                    message = str(error)
                raise ProviderError(f"gemini error: {redact(str(message)[:600], secrets)}")
            feedback = event.get("promptFeedback")
            if isinstance(feedback, dict) and feedback.get("blockReason"):
                blocked = str(feedback["blockReason"])
            candidates = event.get("candidates")
            if isinstance(candidates, list) and candidates:
                candidate = candidates[0] if isinstance(candidates[0], dict) else {}
                content = candidate.get("content")
                if isinstance(content, dict):
                    parts = content.get("parts")
                    if isinstance(parts, list):
                        text = ""
                        for part in parts:
                            if isinstance(part, dict) and not part.get("thought") and isinstance(part.get("text"), str):
                                text += part["text"]
                        if text:
                            yield StreamEvent(text=text)
                reason = _finish_reason(candidate.get("finishReason"))
                if reason:
                    finish_reason = reason
            metadata = event.get("usageMetadata")
            if isinstance(metadata, dict):
                usage.merge(
                    Usage(
                        input_tokens=_int(metadata.get("promptTokenCount")),
                        output_tokens=_int(metadata.get("candidatesTokenCount")),
                        total_tokens=_int(metadata.get("totalTokenCount")),
                    )
                )
        if blocked:
            raise ProviderError(f"gemini blocked the prompt: {blocked}")
        if usage.input_tokens is not None or usage.output_tokens is not None or finish_reason:
            yield StreamEvent(usage=usage, finish_reason=finish_reason)


__all__ = ["GeminiProvider"]
