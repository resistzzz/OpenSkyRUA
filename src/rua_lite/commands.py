"""A small, strict-but-friendly line grammar for robot commands.

A model writes one command per line.  The engine parses each line the moment
its newline arrives, so the first command can run while the model is still
writing the rest of the plan.  Formatting noise models actually produce
(bullets, numbering, code fences, inline backticks, smart quotes, trailing
semicolons) is tolerated.  Prose lines that do not begin with a known verb are
ignored, while a known verb with invalid arguments is a :class:`RejectedLine`.

Grammar::

    move_to X Y          # absolute move in the robot's XY plane (metres)
    rotate DEG           # relative rotation about z (degrees, CCW positive)
    gripper open|close   # open or close the gripper
    wait MS              # wait in milliseconds
    home                 # go to the declared home pose
    stop                 # request an immediate stop
    observe              # request a fresh observation
    say "TEXT"           # show a short message to the human (no motion)
    done "SUMMARY"       # finish the task

The parser never evaluates code and never accepts arbitrary verbs.  A line
that does not parse simply cannot actuate anything.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from .types import ACTUATING_COMMANDS, HARNESS_COMMANDS, ROBOT_COMMANDS

KNOWN_VERBS: frozenset[str] = frozenset(ROBOT_COMMANDS) | frozenset(HARNESS_COMMANDS)
VERB_ALIASES: dict[str, str] = {
    "move": "move_to",
    "goto": "move_to",
    "go": "move_to",
    "drive": "move_to",
    "turn": "rotate",
    "rotate_by": "rotate",
    "grip": "gripper",
    "claw": "gripper",
    "sleep": "wait",
    "pause": "wait",
    "finish": "done",
    "complete": "done",
    "completed": "done",
    "speak": "say",
    "note": "say",
}

TEXT_VERBS: frozenset[str] = frozenset({"say", "done"})
MAX_SAY_CHARS = 500
MAX_DONE_CHARS = 1000
MAX_LINE_CHARS = 4096
MAX_ABS_NUMBER = 1_000_000.0
MAX_SAFE_WAIT_MS = 3_600_000

_SMART = str.maketrans({"“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "‚": "'"})
_BULLET = re.compile(r"^\s*(?:[-*•>]+\s+|\d+[.)]\s+)?")
_FUNC = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\((.*)\)\s*;?\s*$", re.S)
_NUM = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")


@dataclass
class Command:
    """A parsed, syntactically valid command."""

    verb: str
    args: dict[str, Any]
    raw: str
    index: int = 0
    source: str | None = None

    @property
    def actuating(self) -> bool:
        """True for commands that would call the robot actuator layer."""
        return self.verb in ACTUATING_COMMANDS

    @property
    def mutating(self) -> bool:
        """Alias kept for callers that think in terms of robot state changes."""
        return self.verb != "observe" and self.verb in ACTUATING_COMMANDS

    def describe(self) -> str:
        if self.verb in TEXT_VERBS:
            return f"{self.verb} {self.source or self.raw!r}"
        return self.source or self.raw


@dataclass
class RejectedLine:
    """A line that began with a known verb but was not a valid command."""

    raw: str
    reason: str
    index: int = 0


ParsedLine = Command | RejectedLine | None


def _parse_number(token: str, name: str) -> tuple[float | None, str | None]:
    if not _NUM.fullmatch(token):
        return None, f"{name} must be a number, got {token!r}"
    value = float(token)
    if not math.isfinite(value) or abs(value) > MAX_ABS_NUMBER:
        return None, f"{name} is out of the supported range"
    return value, None


def _unquote_text(text: str) -> tuple[str | None, str | None]:
    """Read the text argument of ``say``/``done``.

    Quoted text honours the usual escape sequences.  Unquoted text is accepted
    for robustness and taken verbatim to end of line (trailing ``;`` removed).
    """
    s = text.strip()
    if not s:
        return None, "missing text"
    if s[0] in "\"'":
        quote = s[0]
        out: list[str] = []
        i = 1
        while i < len(s):
            ch = s[i]
            if ch == "\\" and i + 1 < len(s):
                nxt = s[i + 1]
                out.append({"n": "\n", "t": "\t", "r": "\r", quote: quote, "\\": "\\"}.get(nxt, "\\" + nxt))
                i += 2
                continue
            if ch == quote:
                rest = s[i + 1 :].strip()
                if rest not in ("", ";"):
                    return None, "unexpected text after the closing quote"
                return "".join(out), None
            out.append(ch)
            i += 1
        return None, "unterminated quoted text"
    value = s.rstrip(";").strip()
    if not value:
        return None, "missing text"
    return value, None


def _wire_aliases(verb: str) -> str:
    v = verb.strip().lower().replace("-", "_")
    return VERB_ALIASES.get(v, v)


def _clean(line: str) -> str:
    s = line.translate(_SMART).replace("\r", "").strip()
    s = _BULLET.sub("", s, count=1)
    s = s.strip()
    # Remove paired decoration around the whole command, in any order:
    # "`move_to ...`;", "move_to ...;", "`move_to ...`", etc.
    for _ in range(3):
        changed = False
        if s.endswith(";"):
            s = s[:-1].rstrip()
            changed = True
        if len(s) >= 2 and s[0] == "`" and s[-1] == "`":
            s = s[1:-1].strip()
            changed = True
        if not changed:
            break
    return s


def parse_line(line: str, index: int = 0) -> ParsedLine:
    """Parse one line.

    Returns a :class:`Command`, a :class:`RejectedLine`, or ``None`` for empty
    lines, code fences, comments, and prose.  ``None`` is never an error by
    itself; prose is normal model narration.
    """
    if not line or len(line) > MAX_LINE_CHARS:
        if line and len(line) > MAX_LINE_CHARS:
            return RejectedLine(line[:200], f"line is longer than {MAX_LINE_CHARS} characters", index)
        return None
    s = line.translate(_SMART).replace("\r", "").strip()
    if not s or _FENCE.match(s) or s.startswith("#"):
        return None
    s = _clean(s)
    if not s:
        return None

    # tolerate function-call style: move_to(0.5, 0.2), say("hello")
    func = _FUNC.match(s)
    if func:
        verb_part = func.group(1)
        inner = func.group(2).strip()
        s = f"{verb_part} {inner}".strip()

    # Split the verb from its argument text.  A known verb may have no space
    # at all only for zero-argument commands.
    head, sep, rest = s.partition(" ")
    verb = _wire_aliases(head)
    if verb not in KNOWN_VERBS:
        return None  # prose / unknown word, never a command
    rest = rest.strip() if sep else ""

    if verb in TEXT_VERBS:
        if not rest:
            if verb == "done":
                return Command(verb, {"summary": "Task completed."}, line.strip(), index, line.strip())
            return RejectedLine(line.strip(), "say needs text", index)
        text, error = _unquote_text(rest)
        if error is not None:
            return RejectedLine(line.strip(), f"{verb}: {error}", index)
        limit = MAX_SAY_CHARS if verb == "say" else MAX_DONE_CHARS
        assert text is not None
        if len(text) > limit:
            return RejectedLine(line.strip(), f"{verb}: text is longer than {limit} characters", index)
        key = "text" if verb == "say" else "summary"
        return Command(verb, {key: text}, line.strip(), index, line.strip())

    tokens = rest.replace(",", " ").split()
    if verb == "move_to":
        if len(tokens) != 2:
            return RejectedLine(line.strip(), "move_to needs X Y in metres", index)
        x, err = _parse_number(tokens[0], "X")
        if err:
            return RejectedLine(line.strip(), f"move_to: {err}", index)
        y, err = _parse_number(tokens[1], "Y")
        if err:
            return RejectedLine(line.strip(), f"move_to: {err}", index)
        return Command(verb, {"x": x, "y": y}, line.strip(), index, line.strip())

    if verb == "rotate":
        if len(tokens) != 1:
            return RejectedLine(line.strip(), "rotate needs one angle in degrees", index)
        deg, err = _parse_number(tokens[0], "DEG")
        if err:
            return RejectedLine(line.strip(), f"rotate: {err}", index)
        return Command(verb, {"deg": deg}, line.strip(), index, line.strip())

    if verb == "gripper":
        if len(tokens) != 1:
            return RejectedLine(line.strip(), "gripper needs open or close", index)
        state = tokens[0].lower()
        if state in {"open", "opened", "release"}:
            state = "open"
        elif state in {"close", "closed", "grab"}:
            state = "closed"
        else:
            return RejectedLine(line.strip(), "gripper state must be open or close", index)
        return Command(verb, {"state": state}, line.strip(), index, line.strip())

    if verb == "wait":
        if len(tokens) != 1 or not re.fullmatch(r"\d+", tokens[0]):
            return RejectedLine(line.strip(), "wait needs whole milliseconds, e.g. wait 500", index)
        ms = int(tokens[0])
        if ms > MAX_SAFE_WAIT_MS:
            return RejectedLine(line.strip(), f"wait is longer than {MAX_SAFE_WAIT_MS} ms", index)
        return Command(verb, {"ms": ms}, line.strip(), index, line.strip())

    if tokens:
        return RejectedLine(line.strip(), f"{verb} takes no arguments", index)
    return Command(verb, {}, line.strip(), index, line.strip())


def describe_command(command: Command) -> str:
    """A stable human-readable line for telemetry and logs."""
    if command.verb == "move_to":
        return f"move_to {command.args['x']:g} {command.args['y']:g}"
    if command.verb == "rotate":
        return f"rotate {command.args['deg']:g}"
    if command.verb == "gripper":
        return "gripper " + ("close" if command.args["state"] == "closed" else "open")
    if command.verb == "wait":
        return f"wait {command.args['ms']}"
    if command.verb == "say":
        return f"say {command.args['text']!r}"
    if command.verb == "done":
        return f"done {command.args['summary']!r}"
    return command.verb


@dataclass
class LineParser:
    """Stateful helper for consumers that also want to keep ignored prose."""

    prose: list[str] = field(default_factory=list)
    commands: list[Command] = field(default_factory=list)
    rejected: list[RejectedLine] = field(default_factory=list)
    next_index: int = 0

    def feed(self, line: str) -> ParsedLine:
        parsed = parse_line(line, self.next_index)
        self.next_index += 1
        if parsed is None:
            cleaned = _clean(line)
            if cleaned and not _FENCE.match(line) and not cleaned.startswith("#"):
                self.prose.append(line.strip())
        elif isinstance(parsed, Command):
            self.commands.append(parsed)
        else:
            self.rejected.append(parsed)
        return parsed


__all__ = [
    "Command",
    "KNOWN_VERBS",
    "LineParser",
    "MAX_DONE_CHARS",
    "MAX_LINE_CHARS",
    "MAX_SAY_CHARS",
    "ParsedLine",
    "RejectedLine",
    "TEXT_VERBS",
    "VERB_ALIASES",
    "describe_command",
    "parse_line",
]
