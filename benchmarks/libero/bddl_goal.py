"""Minimal BDDL goal reader for the LIBERO demo runner.

Only simple single-goal pick-and-place tasks are supported by the demo skill
layer:

    (In <object> <region-or-object>)
    (On <object> <region-or-object>)

Region symbols often carry a suffix such as ``basket_1_contain_region``; the
zone object is the longest known object name that prefixes the symbol.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

_GOAL_RELATION = re.compile(r"\((In|On)\s+([A-Za-z0-9_]+)\s+([A-Za-z0-9_]+)\)")
_LANGUAGE = re.compile(r"\(:language\s+(.*?)\)", re.S)


class UnsupportedGoal(ValueError):
    """The task does not match the simple demo pick-and-place goal profile."""


@dataclass(frozen=True)
class GoalSpec:
    relation: str
    target_object: str
    zone_object: str
    region_symbol: str

    @property
    def description(self) -> str:
        return f"{self.relation} {self.target_object} -> {self.zone_object}"


def label_from_name(name: str) -> str:
    """``alphabet_soup_1`` -> ``alphabet soup``; keeps other names readable."""
    base = re.sub(r"_\d+$", "", name)
    return base.replace("_", " ").strip() or name


def bddl_language(bddl_text: str) -> str:
    """Return the task language embedded in a BDDL file.

    LIBERO-PRO's language and task perturbation suites store the perturbed
    instruction in ``(:language ...)`` while their benchmark metadata can
    still expose the unperturbed ``task.language``. Use this helper when the
    instruction should follow the BDDL scene definition.
    """
    match = _LANGUAGE.search(bddl_text)
    if not match:
        return ""
    return " ".join(match.group(1).split())


def parse_simple_goal(bddl_text: str, known_objects: Iterable[str]) -> GoalSpec:
    """Return the single In/On goal, or raise :class:`UnsupportedGoal`."""
    marker = bddl_text.find("(:goal")
    if marker < 0:
        raise UnsupportedGoal("BDDL file has no (:goal section")
    goal_text = bddl_text[marker:]
    relations = _GOAL_RELATION.findall(goal_text)
    if not relations:
        raise UnsupportedGoal("goal is not a simple pick-and-place predicate")
    if len(relations) > 1:
        raise UnsupportedGoal(f"goal has {len(relations)} place predicates; only one is supported")
    relation, target, region = relations[0]
    names = sorted({str(item) for item in known_objects}, key=len, reverse=True)
    zone = next(
        (name for name in names if region == name or region.startswith(name + "_")),
        None,
    )
    if zone is None:
        raise UnsupportedGoal(f"could not match goal region {region!r} to a known object")
    if zone == target:
        raise UnsupportedGoal("goal target and zone resolve to the same object")
    return GoalSpec(relation=relation, target_object=target, zone_object=zone, region_symbol=region)


__all__ = ["GoalSpec", "UnsupportedGoal", "bddl_language", "label_from_name", "parse_simple_goal"]
