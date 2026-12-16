"""Checks that answer: can this machine run a robot task right now?"""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass
from typing import Any

from .providers import build_provider, parse_provider_spec
from .providers.base import ChatMessage, ChatRequest
from .redact import redact
from .types import Observation, ProviderError, RobotSpec, RuaError
from .version import __version__

PASS = "PASS"
FAIL = "FAIL"
WARN = "WARN"
INFO = "INFO"


@dataclass(frozen=True)
class Check:
    group: str
    name: str
    status: str
    detail: str = ""
    hint: str = ""


def environment_checks() -> list[Check]:
    checks = [
        Check(
            "Environment",
            "Python",
            PASS if sys.version_info >= (3, 10) else FAIL,
            f"{sys.version.split()[0]} ({sys.executable})",
            "" if sys.version_info >= (3, 10) else "OpenSkyRUA needs Python 3.10 or newer.",
        ),
        Check("Environment", "OpenSkyRUA", PASS, __version__),
        Check("Environment", "platform", INFO, sys.platform),
    ]
    return checks


def spec_checks(spec: RobotSpec, observation: Observation | None) -> list[Check]:
    """Check that every advertised capability has enough declared envelope."""
    checks: list[Check] = []
    checks.append(Check("Robot", "capabilities", INFO, ", ".join(spec.capabilities)))
    if spec.confirm_actions:
        checks.append(Check("Robot", "confirmations", INFO, "required for: " + ", ".join(spec.confirm_actions)))
    hint = (
        "Advertised actions need a complete safety envelope. Add limits/workspace/home to the "
        "robot spec, and a pose to observations when move_to is advertised."
    )
    if "move_to" in spec.capabilities:
        missing: list[str] = []
        if "max_step_m" not in spec.limits:
            missing.append("limits.max_step_m")
        if spec.workspace is None:
            missing.append("workspace.x/workspace.y")
        if observation is None or observation.pose is None:
            missing.append("pose in observe()")
        if missing:
            checks.append(Check("Robot", "move_to envelope", FAIL, "missing: " + ", ".join(missing), hint))
        else:
            assert spec.workspace is not None
            checks.append(
                Check(
                    "Robot",
                    "move_to envelope",
                    PASS,
                    f"max step {spec.limits['max_step_m']:g} m; workspace x={spec.workspace['x']} "
                    f"y={spec.workspace['y']}",
                )
            )
    if "rotate" in spec.capabilities:
        if "max_rotate_deg" not in spec.limits:
            checks.append(Check("Robot", "rotate envelope", FAIL, "missing: limits.max_rotate_deg", hint))
        else:
            checks.append(Check("Robot", "rotate envelope", PASS, f"max {spec.limits['max_rotate_deg']:g} deg per command"))
    if "wait" in spec.capabilities:
        if "max_wait_ms" not in spec.limits:
            checks.append(Check("Robot", "wait envelope", FAIL, "missing: limits.max_wait_ms", hint))
        else:
            checks.append(Check("Robot", "wait envelope", PASS, f"max {spec.limits['max_wait_ms']:g} ms per command"))
    if "home" in spec.capabilities and spec.home is None:
        checks.append(Check("Robot", "home envelope", FAIL, "missing: home pose", hint))
    if "stop" not in spec.capabilities:
        checks.append(Check("Robot", "stop", FAIL, "the stop capability is required"))
    else:
        checks.append(Check("Robot", "stop", PASS, "stop is accepted at every point"))
    if observation is not None:
        if observation.images:
            checks.append(
                Check(
                    "Robot",
                    "camera",
                    INFO,
                    f"{len(observation.images)} image(s) supplied; vision models can receive them",
                )
            )
        else:
            checks.append(Check("Robot", "camera", INFO, "no images supplied; the agent works from structured observations"))
    return checks


def robot_checks(robot: Any) -> tuple[list[Check], RobotSpec | None]:
    """Describe, observe once, and validate the safety envelope."""
    checks: list[Check] = []
    spec: RobotSpec | None = None
    try:
        spec = robot.describe()
    except Exception as exc:
        checks.append(
            Check(
                "Robot",
                "describe",
                FAIL,
                redact(str(exc) or type(exc).__name__),
                "For a bridge, check that it writes protocol JSON lines to stdout and declares a valid spec.",
            )
        )
        return checks, None
    checks.append(Check("Robot", "describe", PASS, f"{spec.name} ({spec.kind})"))
    observation: Observation | None = None
    started = time.perf_counter()
    try:
        observation = robot.observe()
        elapsed_ms = (time.perf_counter() - started) * 1000
        if not isinstance(observation, Observation):
            raise TypeError("observe() did not return an Observation")
        checks.append(Check("Robot", "observe", PASS, f"{observation.short()} ({elapsed_ms:.0f} ms)"))
    except Exception as exc:
        checks.append(
            Check(
                "Robot",
                "observe",
                FAIL,
                redact(str(exc) or type(exc).__name__),
                "The adapter must answer observe() with a valid observation. Check the robot connection and logs.",
            )
        )
    checks.extend(spec_checks(spec, observation))
    return checks, spec


def provider_checks(
    provider_spec: str,
    *,
    base_url: str | None = None,
    api_key_env: str | None = None,
    probe: bool = False,
    timeout_s: float = 120.0,
) -> list[Check]:
    checks: list[Check] = []
    provider = None
    try:
        vendor, model = parse_provider_spec(provider_spec)
        provider = build_provider(
            provider_spec, base_url=base_url, api_key_env=api_key_env, timeout_s=timeout_s
        )
        checks.append(Check("Provider", "config", PASS, f"{provider.name} (vendor {vendor}, model {model})"))
    except (ProviderError, RuaError) as exc:
        checks.append(
            Check(
                "Provider",
                "config",
                FAIL,
                redact(str(exc)),
                "Set the provider's API key variable, or pass --api-key-env NAME. Local providers need no key.",
            )
        )
        return checks
    except Exception as exc:
        checks.append(Check("Provider", "config", FAIL, redact(str(exc) or type(exc).__name__)))
        return checks

    try:
        if not probe:
            checks.append(
                Check(
                    "Provider",
                    "network",
                    INFO,
                    "not contacted. Pass --probe to send one tiny request (may cost a few tokens).",
                )
            )
            return checks
        if provider.name.startswith("demo:"):
            checks.append(Check("Provider", "probe", INFO, "offline demo provider; no network request needed"))
            return checks
        request = ChatRequest(
            system="You are a connectivity check. Reply with the single word OK.",
            messages=(ChatMessage("user", "Reply with OK."),),
            max_tokens=16,
            temperature=0.0,
        )
        started = time.perf_counter()
        parts: list[str] = []
        for event in provider.stream(request):
            if event.text:
                parts.append(event.text)
        elapsed_ms = (time.perf_counter() - started) * 1000
        reply = "".join(parts).strip()
        if not reply:
            checks.append(Check("Provider", "probe", FAIL, "the provider returned an empty reply"))
        else:
            preview = " ".join(reply.split())[:80]
            checks.append(Check("Provider", "probe", PASS, f"reply {preview!r} in {elapsed_ms:.0f} ms"))
    except Exception as exc:
        checks.append(
            Check(
                "Provider",
                "probe",
                FAIL,
                redact(str(exc) or type(exc).__name__),
                "Check the model name, base URL, API key, network access, and provider status.",
            )
        )
    finally:
        close = getattr(provider, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass
    return checks


def has_failures(checks: list[Check]) -> bool:
    return any(check.status == FAIL for check in checks)


def format_checks(checks: list[Check]) -> str:
    lines: list[str] = []
    current_group = None
    for check in checks:
        if check.group != current_group:
            if current_group is not None:
                lines.append("")
            lines.append(check.group)
            current_group = check.group
        detail = f" {check.detail}" if check.detail else ""
        lines.append(f"  [{check.status}] {check.name}:{detail}".rstrip())
        if check.hint:
            lines.append(f"         hint: {check.hint}")
    return "\n".join(lines)


__all__ = [
    "FAIL",
    "INFO",
    "PASS",
    "WARN",
    "Check",
    "environment_checks",
    "format_checks",
    "has_failures",
    "provider_checks",
    "robot_checks",
    "spec_checks",
]
