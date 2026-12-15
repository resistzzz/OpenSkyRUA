"""Unit tests for the optional LIBERO BDDL goal reader (no LIBERO needed)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "benchmarks" / "libero" / "bddl_goal.py"
_SPEC = importlib.util.spec_from_file_location("rua_lite_bddl_goal_test", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MODULE = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MODULE
_SPEC.loader.exec_module(_MODULE)

GoalSpec = _MODULE.GoalSpec
UnsupportedGoal = _MODULE.UnsupportedGoal
bddl_language = _MODULE.bddl_language
label_from_name = _MODULE.label_from_name
parse_simple_goal = _MODULE.parse_simple_goal


class GoalParserTests(unittest.TestCase):
    def test_in_relation_with_region_suffix(self):
        text = """
        (define (problem LIBERO_Floor_Manipulation)
          (:goal
            (And (In alphabet_soup_1 basket_1_contain_region))
          )
        )
        """
        goal = parse_simple_goal(text, ["alphabet_soup_1", "basket_1", "butter_1"])
        self.assertEqual(
            goal,
            GoalSpec(
                relation="In",
                target_object="alphabet_soup_1",
                zone_object="basket_1",
                region_symbol="basket_1_contain_region",
            ),
        )

    def test_on_relation(self):
        text = "(define (problem X) (:goal (And (On akita_black_bowl_1 plate_1))))"
        goal = parse_simple_goal(text, ["akita_black_bowl_1", "plate_1"])
        self.assertEqual(goal.relation, "On")
        self.assertEqual(goal.zone_object, "plate_1")

    def test_longest_object_prefix_wins(self):
        text = "(define (problem X) (:goal (And (In a_1 plate_10_region))))"
        goal = parse_simple_goal(text, ["plate_1", "plate_10"])
        self.assertEqual(goal.zone_object, "plate_10")

    def test_rejects_non_place_goal(self):
        text = "(define (problem X) (:goal (And (Open wooden_cabinet_1_middle_region))))"
        with self.assertRaises(UnsupportedGoal):
            parse_simple_goal(text, ["wooden_cabinet_1"])

    def test_rejects_multiple_place_predicates(self):
        text = (
            "(define (problem X) (:goal (And "
            "(In alphabet_soup_1 basket_1) (In tomato_sauce_1 basket_1))))"
        )
        with self.assertRaises(UnsupportedGoal):
            parse_simple_goal(text, ["alphabet_soup_1", "tomato_sauce_1", "basket_1"])

    def test_rejects_unknown_region(self):
        text = "(define (problem X) (:goal (And (In soup_1 mystery_region))))"
        with self.assertRaises(UnsupportedGoal):
            parse_simple_goal(text, ["soup_1", "basket_1"])

    def test_label_from_name(self):
        self.assertEqual(label_from_name("alphabet_soup_1"), "alphabet soup")
        self.assertEqual(label_from_name("basket"), "basket")

    def test_bddl_language_extracts_perturbed_instruction(self):
        text = """
        (define (problem X)
          (:language grab alphabet soup and put it into basket)
          (:goal (And (In alphabet_soup_1 basket_1_contain_region)))
        )
        """
        self.assertEqual(bddl_language(text), "grab alphabet soup and put it into basket")
        self.assertEqual(bddl_language("(define (problem X) (:goal (And (On a_1 b_1))))"), "")


if __name__ == "__main__":
    unittest.main()
