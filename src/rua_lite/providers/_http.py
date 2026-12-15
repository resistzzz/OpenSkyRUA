"""Minimal HTTP + Server-Sent Events support on the standard library.

Only streaming POST requests are needed.  Errors are converted into
:class:`ProviderError` with no request headers and with known key values
redacted, so a provider failure never leaks a credential into the terminal or
the run log.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from ..redact import redact, scrub
from ..types import ProviderError
from ..version import __version__


def _error_detail(body: str, secrets: Iterable[str]) -> str:
    """Extract a short, safe error message from a provider response body."""
    text = (body or "").strip()
    if text:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            error = parsed.get("error")
            if isinstance(error, dict):
                message = error.get("message") or error.get("detail") or error.get("type")
            elif isinstance(error, str):
                message = error
            else:
                message = parsed.get("message") or parsed.get("detail")
            if isinstance(message, str) and message.strip():
                return redact(message.strip()[:700], secrets)
        return redact(" ".join(text.split())[:500], secrets)
    return ""


def _http_error(exc: urllib.error.HTTPError, provider: str, secrets: Iterable[str]) -> ProviderError:
    body = ""
    try:
        raw = exc.read(8000)
        body = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
    except Exception:
        body = ""
    finally:
        try:
            exc.close()
        except Exception:
            pass
    detail = _error_detail(body, secrets)
    suffix = f": {detail}" if detail else ""
    return ProviderError(f"{provider} returned HTTP {exc.code}{suffix}")


def _stream_error(exc: BaseException, provider: str, secrets: Iterable[str]) -> ProviderError:
    message = redact(str(exc) or type(exc).__name__, secrets)
    return ProviderError(f"{provider} stream failed: {message[:500]}")


def sse_json(response: Any) -> Iterator[dict[str, Any]]:
    """Yield parsed JSON objects from an SSE response, stopping at [DONE]."""
    for raw_line in response:
        if isinstance(raw_line, (bytes, bytearray)):
            line = raw_line.decode("utf-8", "replace")
        else:
            line = str(raw_line)
        line = line.rstrip("\r\n")
        if not line or line.startswith(":") or not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data:
            continue
        if data == "[DONE]":
            break
        try:
            value = json.loads(data)
        except json.JSONDecodeError as exc:
            raise ProviderError(f"provider sent invalid SSE JSON: {data[:160]}") from exc
        if isinstance(value, dict):
            yield value


def post_sse(
    url: str,
    payload: Mapping[str, Any],
    headers: Mapping[str, str],
    *,
    provider: str,
    timeout_s: float = 120.0,
    secrets: Iterable[str] = (),
) -> Iterator[dict[str, Any]]:
    """POST JSON and yield parsed SSE objects from the streamed response."""
    secrets = tuple(secrets)
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
    request_headers = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
        "User-Agent": f"rua-lite/{__version__}",
    }
    for key, value in headers.items():
        request_headers[key] = value
    request = urllib.request.Request(url, data=body, headers=request_headers, method="POST")
    try:
        response = urllib.request.urlopen(request, timeout=timeout_s)
    except urllib.error.HTTPError as exc:
        raise _http_error(exc, provider, secrets) from None
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        message = redact(str(reason), secrets)
        raise ProviderError(f"{provider} request failed: {message[:400]}") from None
    except TimeoutError as exc:
        raise ProviderError(f"{provider} request timed out after {timeout_s:g}s") from exc
    except OSError as exc:
        raise _stream_error(exc, provider, secrets) from None
    try:
        with response:
            try:
                yield from sse_json(response)
            except ProviderError:
                raise
            except TimeoutError as exc:
                raise ProviderError(f"{provider} stream timed out after {timeout_s:g}s") from exc
            except OSError as exc:
                raise _stream_error(exc, provider, secrets) from None
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass


def safe_error_value(value: Any, secrets: Iterable[str] = ()) -> dict[str, Any]:
    """A scrubbed, bounded copy of an error payload for logs."""
    if isinstance(value, Mapping):
        cleaned = scrub(dict(value), tuple(secrets))
        return cleaned if isinstance(cleaned, dict) else {}
    return {"message": redact(str(value), tuple(secrets))[:500]}


__all__ = ["_error_detail", "post_sse", "safe_error_value", "sse_json"]
