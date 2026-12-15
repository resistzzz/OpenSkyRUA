"""Parser tests."""

from __future__ import annotations

import unittest

from rua_lite.commands import (
    MAX_LINE_CHARS,
    MAX_SAY_CHARS,
    Command,
    LineParser,
    RejectedLine,
    describe_command,
    parse_line,
)


class ParseLineTests(unittest.TestCase):
    def test_move_to_coordinates_and_metadata(self):
        parsed = parse_line("move_to 0.5 -0.25", 7)
        self.assertIsInstance(parsed, Command)
        assert isinstance(parsed, Command)
        self.assertEqual(parsed.verb, "move_to")
        self.assertEqual(parsed.args, {"x": 0.5, "y": -0.25})
        self.assertEqual(parsed.index, 7)
        self.assertTrue(parsed.actuating)
        self.assertEqual(describe_command(parsed), "move_to 0.5 -0.25")

    def test_rotate_wait_home_stop_observe(self):
        self.assertEqual(parse_line("rotate -90").args, {"deg": -90.0})
        self.assertEqual(parse_line("wait 500").args, {"ms": 500})
        self.assertEqual(parse_line("home").args, {})
        self.assertEqual(parse_line("stop").args, {})
        self.assertEqual(parse_line("observe").args, {})
        self.assertFalse(parse_line("observe").actuating)  # type: ignore[union-attr]

    def test_gripper_spellings_and_describe(self):
        for text, expected in [
            ("gripper open", "open"),
            ("gripper close", "closed"),
            ("gripper closed", "closed"),
            ("gripper opened", "open"),
            ("grip grab", "closed"),
            ("claw release", "open"),
        ]:
            parsed = parse_line(text)
            self.assertIsInstance(parsed, Command, text)
            assert isinstance(parsed, Command)
            self.assertEqual(parsed.args["state"], expected)
        parsed = parse_line("gripper close")
        assert isinstance(parsed, Command)
        self.assertEqual(describe_command(parsed), "gripper close")

    def test_say_done_quotes_and_bare_done(self):
        say = parse_line('say "hello \\"robot\\""')
        assert isinstance(say, Command)
        self.assertEqual(say.args["text"], 'hello "robot"')
        done = parse_line("done 'all done'")
        assert isinstance(done, Command)
        self.assertEqual(done.args["summary"], "all done")
        unquoted = parse_line("done finished, thanks")
        assert isinstance(unquoted, Command)
        self.assertEqual(unquoted.args["summary"], "finished, thanks")
        bare = parse_line("done")
        assert isinstance(bare, Command)
        self.assertIn("summary", bare.args)
        self.assertIsInstance(parse_line("say"), RejectedLine)
        self.assertIsInstance(parse_line("done 'unterminated"), RejectedLine)
        self.assertIsInstance(parse_line("done 'text' trailing"), RejectedLine)

    def test_formatting_tolerance(self):
        cases = [
            "- move_to 0.50, 0.25",
            "1. `move_to 0.50, 0.25`;",
            "`move_to 0.50 0.25`",
            "move_to(0.50, 0.25)",
            "MOVE-TO 0.50 0.25",
            "  move_to   0.50   0.25  ",
        ]
        for text in cases:
            with self.subTest(text=text):
                parsed = parse_line(text)
                self.assertIsInstance(parsed, Command)
                assert isinstance(parsed, Command)
                self.assertEqual(parsed.args, {"x": 0.5, "y": 0.25})

    def test_smart_quotes_and_function_style_text(self):
        parsed = parse_line('say “hello world”')
        assert isinstance(parsed, Command)
        self.assertEqual(parsed.args["text"], "hello world")
        parsed = parse_line('done("all done, thanks")')
        assert isinstance(parsed, Command)
        self.assertEqual(parsed.args["summary"], "all done, thanks")
        parsed = parse_line("speak(hello there)")
        assert isinstance(parsed, Command)
        self.assertEqual(parsed.verb, "say")
        self.assertEqual(parsed.args["text"], "hello there")

    def test_aliases(self):
        self.assertEqual(parse_line("move 0.1 0.2").verb, "move_to")  # type: ignore[union-attr]
        self.assertEqual(parse_line("goto 0.1 0.2").verb, "move_to")  # type: ignore[union-attr]
        self.assertEqual(parse_line("turn 30").verb, "rotate")  # type: ignore[union-attr]
        self.assertEqual(parse_line("sleep 10").verb, "wait")  # type: ignore[union-attr]
        self.assertEqual(parse_line("finish \"done\"").verb, "done")  # type: ignore[union-attr]
        self.assertEqual(parse_line("speak \"hi\"").verb, "say")  # type: ignore[union-attr]

    def test_prose_fences_and_comments_are_not_commands(self):
        for text in [
            "",
            "   ",
            "Here is the plan:",
            "pick up the red cube",
            "```",
            "```text",
            "# a comment",
            "navigate to the dock",
            "unknown 0.1 0.2",
        ]:
            with self.subTest(text=text):
                self.assertIsNone(parse_line(text))

    def test_prose_around_valid_commands_is_ignored_by_parser(self):
        parser = LineParser()
        self.assertIsNone(parser.feed("I will move now."))
        self.assertIsInstance(parser.feed("move_to 0.1 0.2"), Command)
        self.assertIsInstance(parser.feed("gripper side"), RejectedLine)
        self.assertEqual(parser.prose, ["I will move now."])
        self.assertEqual(len(parser.commands), 1)
        self.assertEqual(len(parser.rejected), 1)

    def test_invalid_arguments_are_rejected(self):
        bad = [
            "move_to 0.1",
            "move_to 0.1 0.2 0.3",
            "move_to nan 0",
            "move_to inf 0",
            "move_to 1e999 0",
            "move_to 0.1 nope",
            "rotate",
            "rotate 10 20",
            "rotate nope",
            "gripper",
            "gripper sideways",
            "wait",
            "wait -1",
            "wait 1.5",
            "wait 3600001",
            "home now",
            "observe now",
            "stop please",
            "say " + ("x" * (MAX_SAY_CHARS + 1)),
        ]
        for text in bad:
            with self.subTest(text=text):
                self.assertIsInstance(parse_line(text), RejectedLine)

    def test_known_verb_with_too_many_or_no_arguments(self):
        self.assertIsInstance(parse_line("move_to 0.1 0.2 extra"), RejectedLine)
        self.assertIsInstance(parse_line("done \"a\" \"b\""), RejectedLine)
        self.assertIsInstance(parse_line("say \"hi\" trailing"), RejectedLine)

    def test_very_long_lines_are_rejected(self):
        self.assertIsInstance(parse_line("move_to 0.1 0.2" + " " * (MAX_LINE_CHARS + 1)), RejectedLine)
        self.assertIsInstance(parse_line("x" * (MAX_LINE_CHARS + 1)), RejectedLine)

    def test_command_limits_accept_edges(self):
        self.assertEqual(parse_line("wait 0").args, {"ms": 0})  # type: ignore[union-attr]
        self.assertEqual(parse_line("wait 3600000").args, {"ms": 3600000})  # type: ignore[union-attr]
        self.assertEqual(parse_line("move_to 01 2e1").args, {"x": 1.0, "y": 20.0})  # type: ignore[union-attr]

    def test_raw_and_aliases_stay_available(self):
        parsed = parse_line("finish")
        assert isinstance(parsed, Command)
        self.assertEqual(parsed.verb, "done")
        self.assertEqual(parsed.raw, "finish")

    def test_quoted_text_escapes(self):
        parsed = parse_line('say "line\\nnext"')
        assert isinstance(parsed, Command)
        self.assertEqual(parsed.args["text"], "line\nnext")
        parsed = parse_line('say "back\\\\slash"')
        assert isinstance(parsed, Command)
        self.assertEqual(parsed.args["text"], "back\\slash")


if __name__ == "__main__":
    unittest.main()
