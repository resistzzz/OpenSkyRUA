"""Provider adapter, streaming HTTP, and factory tests."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from rua_lite.adapters import SimAdapter
from rua_lite.prompt import build_system_prompt, initial_user_message
from rua_lite.providers import build_provider, parse_provider_spec
from rua_lite.providers.anthropic import AnthropicProvider
from rua_lite.providers.base import ChatMessage, ChatRequest, Usage
from rua_lite.providers.demo import DemoProvider
from rua_lite.providers.gemini import GeminiProvider
from rua_lite.providers.openai_compatible import OpenAICompatibleProvider
from rua_lite.sim import get_scene
from rua_lite.types import Image, Observation, Pose, ProviderError
from tests.helpers import SSE_DONE, LocalModelServer, sse

NO_PROXY_ENV = {"NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}


class ProviderSpecTests(unittest.TestCase):
    def test_parse_specs(self):
        self.assertEqual(parse_provider_spec("openai:gpt-x"), ("openai", "gpt-x"))
        self.assertEqual(parse_provider_spec("openrouter:anthropic/claude-x"), ("openrouter", "anthropic/claude-x"))
        self.assertEqual(parse_provider_spec("openai:model:with:colons"), ("openai", "model:with:colons"))
        self.assertEqual(parse_provider_spec("demo"), ("demo", "auto"))
        self.assertEqual(parse_provider_spec("demo:"), ("demo", "auto"))
        self.assertEqual(parse_provider_spec("google:gemini-x"), ("gemini", "gemini-x"))
        self.assertEqual(parse_provider_spec("deepseek:deepseek-flash"), ("deepseek", "deepseek-flash"))
        self.assertEqual(parse_provider_spec("deepseek:DeepSeek-V4.1-Flash"), ("deepseek", "deepseek-flash"))
        self.assertEqual(parse_provider_spec("openai_compatible:my-model"), ("openai-compatible", "my-model"))
        self.assertEqual(parse_provider_spec("lm-studio:local-model"), ("lmstudio", "local-model"))
        self.assertEqual(parse_provider_spec("fake"), ("demo", "auto"))

    def test_parse_errors(self):
        for spec in ["", "openai", "openai:", "unknown:model", "openai:   "]:
            with self.subTest(spec=spec):
                with self.assertRaises(ProviderError):
                    parse_provider_spec(spec)

    def test_build_demo_has_no_environment_requirement(self):
        with patch.dict(os.environ, {}, clear=True):
            provider = build_provider("demo")
        self.assertIsInstance(provider, DemoProvider)
        self.assertEqual(provider.name, "demo:auto")

    def test_openai_requires_key_unless_explicit_env(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ProviderError) as ctx:
                build_provider("openai:gpt-x")
            self.assertIn("OPENAI_API_KEY", str(ctx.exception))
            with self.assertRaises(ProviderError):
                build_provider("openai:gpt-x", api_key_env="MY_TOKEN")
        with patch.dict(os.environ, {"MY_TOKEN": "secret-value"}, clear=True):
            provider = build_provider("openai:gpt-x", api_key_env="MY_TOKEN")
            self.assertEqual(provider.name, "openai:gpt-x")
            self.assertEqual(provider._api_key, "secret-value")

    def test_provider_base_urls_and_keys(self):
        env = {
            "OPENAI_API_KEY": "openai-key",
            "OPENROUTER_API_KEY": "openrouter-key",
            "DEEPSEEK_API_KEY": "deepseek-key",
            "ANTHROPIC_API_KEY": "anthropic-key",
            "GOOGLE_API_KEY": "google-key",
            "RUA_LITE_API_KEY": "compat-key",
            "RUA_LITE_BASE_URL": "http://127.0.0.1:9999/v1",
        }
        with patch.dict(os.environ, env, clear=True):
            openai = build_provider("openai:m")
            self.assertIsInstance(openai, OpenAICompatibleProvider)
            self.assertEqual(openai.base_url, "https://api.openai.com/v1")
            openrouter = build_provider("openrouter:m")
            self.assertEqual(openrouter.base_url, "https://openrouter.ai/api/v1")
            self.assertIn("X-Title", openrouter._extra_headers)
            deepseek = build_provider("deepseek:DeepSeek-V4.1-Flash")
            self.assertIsInstance(deepseek, OpenAICompatibleProvider)
            self.assertEqual(deepseek.name, "deepseek:deepseek-flash")
            self.assertEqual(deepseek.base_url, "https://api.deepseek.com")
            self.assertEqual(deepseek._api_key, "deepseek-key")
            self.assertIsInstance(build_provider("anthropic:m"), AnthropicProvider)
            self.assertIsInstance(build_provider("gemini:m"), GeminiProvider)
            self.assertEqual(build_provider("gemini:m")._api_key, "google-key")
            compatible = build_provider("openai-compatible:m")
            self.assertEqual(compatible.base_url, "http://127.0.0.1:9999/v1")
            self.assertEqual(compatible._api_key, "compat-key")
            local = build_provider("ollama:m")
            self.assertEqual(local.base_url, "http://127.0.0.1:11434/v1")
            self.assertIsNone(local._api_key)

    def test_missing_or_bad_base_url(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ProviderError):
                build_provider("openai-compatible:m")
            with self.assertRaises(ProviderError):
                build_provider("openai-compatible:m", base_url="localhost:8080/v1")
        with patch.dict(os.environ, {"RUA_LITE_API_KEY": "k"}, clear=True):
            provider = build_provider("openai-compatible:m", base_url="http://example.test/v1/")
            self.assertEqual(provider.base_url, "http://example.test/v1")

    def test_openai_key_is_not_forwarded_to_a_custom_compatible_endpoint(self):
        env = {"OPENAI_API_KEY": "openai-only-key", "RUA_LITE_BASE_URL": "http://example.test/v1"}
        with patch.dict(os.environ, env, clear=True):
            provider = build_provider("openai-compatible:m")
            self.assertIsNone(provider._api_key)
            with self.assertRaises(ProviderError):
                build_provider("openai-compatible:m", api_key_env="MISSING_KEY")


class OpenAIStreamTests(unittest.TestCase):
    def make_provider(self, server, vendor="openai", key="sk-test1234567890"):
        return OpenAICompatibleProvider(
            "gpt-test",
            vendor=vendor,
            base_url=f"{server.url}/v1",
            api_key=key,
        )

    def test_stream_text_usage_finish_and_request_shape(self):
        def responder(_request):
            chunks = [
                sse({"choices": [{"delta": {"content": "move_"}}]}),
                sse({"choices": [{"delta": {"content": "to 0.1 0.0\n"}, "finish_reason": None}]}),
                sse(
                    {
                        "choices": [{"delta": {}, "finish_reason": "stop"}],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
                    }
                ),
                SSE_DONE,
            ]
            return 200, "text/event-stream", chunks

        request = ChatRequest(
            system="system prompt",
            messages=(ChatMessage("user", "hello", (Image(b"png-bytes", "image/png", "cam"),)),),
            max_tokens=111,
        )
        with patch.dict(os.environ, NO_PROXY_ENV), LocalModelServer(responder) as server:
            provider = self.make_provider(server)
            events = list(provider.stream(request))
            self.assertEqual("".join(event.text for event in events), "move_to 0.1 0.0\n")
            usage = Usage()
            for event in events:
                usage.merge(event.usage)
            self.assertEqual((usage.input_tokens, usage.output_tokens, usage.total_tokens), (10, 4, 14))
            self.assertEqual([event.finish_reason for event in events if event.finish_reason], ["stop"])
            self.assertEqual(len(server.requests), 1)
            recorded = server.requests[0]
            self.assertEqual(recorded["path"], "/v1/chat/completions")
            self.assertEqual(recorded["headers"]["authorization"], "Bearer sk-test1234567890")
            body = recorded["body"]
            self.assertEqual(body["model"], "gpt-test")
            self.assertEqual(body["max_completion_tokens"], 111)
            self.assertNotIn("max_tokens", body)
            self.assertEqual(body["stream_options"], {"include_usage": True})
            self.assertEqual(body["messages"][0], {"role": "system", "content": "system prompt"})
            user = body["messages"][1]
            self.assertEqual(user["role"], "user")
            self.assertEqual(user["content"][0], {"type": "text", "text": "hello"})
            self.assertEqual(user["content"][1]["type"], "image_url")
            self.assertTrue(user["content"][1]["image_url"]["url"].startswith("data:image/png;base64,"))

    def test_deepseek_vendor_uses_max_tokens_and_bearer_auth(self):
        def responder(_request):
            return 200, "text/event-stream", [
                sse({"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]}),
                SSE_DONE,
            ]

        request = ChatRequest(system="", messages=(ChatMessage("user", "hi"),), max_tokens=40)
        with patch.dict(os.environ, NO_PROXY_ENV), LocalModelServer(responder) as server:
            provider = self.make_provider(server, vendor="deepseek", key="deepseek-test-key")
            events = list(provider.stream(request))
            self.assertEqual("".join(event.text for event in events), "ok")
            recorded = server.requests[0]
            self.assertEqual(recorded["headers"]["authorization"], "Bearer deepseek-test-key")
            body = recorded["body"]
            self.assertEqual(body["max_tokens"], 40)
            self.assertNotIn("max_completion_tokens", body)

    def test_other_vendors_use_max_tokens_without_stream_options(self):
        def responder(_request):
            return 200, "text/event-stream", [
                sse({"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]}),
                SSE_DONE,
            ]

        request = ChatRequest(system="", messages=(ChatMessage("user", "hi"),), max_tokens=50)
        with patch.dict(os.environ, NO_PROXY_ENV), LocalModelServer(responder) as server:
            provider = self.make_provider(server, vendor="ollama", key="")
            events = list(provider.stream(request))
            self.assertEqual("".join(event.text for event in events), "ok")
            body = server.requests[0]["body"]
            self.assertEqual(body["max_tokens"], 50)
            self.assertNotIn("max_completion_tokens", body)
            self.assertNotIn("stream_options", body)
            self.assertNotIn("authorization", server.requests[0]["headers"])
            self.assertEqual(body["messages"][0], {"role": "user", "content": "hi"})

    def test_http_error_is_reported_and_redacted(self):
        def responder(_request):
            return 401, "application/json", '{"error":{"message":"bad key sk-test1234567890"}}'

        request = ChatRequest(system="", messages=(ChatMessage("user", "hi"),), max_tokens=10)
        with patch.dict(os.environ, NO_PROXY_ENV), LocalModelServer(responder) as server:
            provider = self.make_provider(server)
            with self.assertRaises(ProviderError) as ctx:
                list(provider.stream(request))
            message = str(ctx.exception)
            self.assertIn("HTTP 401", message)
            self.assertNotIn("sk-test1234567890", message)
            self.assertIn("[REDACTED]", message)

    def test_sse_error_event_raises(self):
        def responder(_request):
            return 200, "text/event-stream", [sse({"error": {"message": "quota exceeded"}})]

        request = ChatRequest(system="", messages=(ChatMessage("user", "hi"),), max_tokens=10)
        with patch.dict(os.environ, NO_PROXY_ENV), LocalModelServer(responder) as server:
            provider = self.make_provider(server)
            with self.assertRaises(ProviderError) as ctx:
                list(provider.stream(request))
            self.assertIn("quota exceeded", str(ctx.exception))

    def test_bad_sse_json_is_reported(self):
        def responder(_request):
            return 200, "text/event-stream", ["data: {not json}\n\n"]

        request = ChatRequest(system="", messages=(ChatMessage("user", "hi"),), max_tokens=10)
        with patch.dict(os.environ, NO_PROXY_ENV), LocalModelServer(responder) as server:
            provider = self.make_provider(server)
            with self.assertRaises(ProviderError):
                list(provider.stream(request))


class AnthropicStreamTests(unittest.TestCase):
    def test_stream_and_payload(self):
        def responder(_request):
            return 200, "text/event-stream", [
                sse({"type": "message_start", "message": {"usage": {"input_tokens": 12, "output_tokens": 1}}}),
                sse({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "hello "}}),
                sse({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "robot"}}),
                sse(
                    {
                        "type": "message_delta",
                        "delta": {"stop_reason": "max_tokens"},
                        "usage": {"output_tokens": 7},
                    }
                ),
                sse({"type": "message_stop"}),
            ]

        image = Image(b"jpeg-bytes", "image/jpeg", "cam")
        request = ChatRequest(
            system="be careful",
            messages=(
                ChatMessage("user", "look", (image,)),
                ChatMessage("assistant", "ok"),
                ChatMessage("user", "next"),
            ),
            max_tokens=77,
        )
        with patch.dict(os.environ, NO_PROXY_ENV), LocalModelServer(responder) as server:
            provider = AnthropicProvider("claude-test", base_url=f"{server.url}/v1", api_key="anthropic-secret")
            events = list(provider.stream(request))
            self.assertEqual("".join(event.text for event in events), "hello robot")
            usage = Usage()
            finish = None
            for event in events:
                usage.merge(event.usage)
                finish = event.finish_reason or finish
            self.assertEqual((usage.input_tokens, usage.output_tokens, usage.total_tokens), (12, 7, 19))
            self.assertEqual(finish, "length")
            recorded = server.requests[0]
            self.assertEqual(recorded["path"], "/v1/messages")
            self.assertEqual(recorded["headers"]["x-api-key"], "anthropic-secret")
            self.assertEqual(recorded["headers"]["anthropic-version"], "2023-06-01")
            body = recorded["body"]
            self.assertEqual(body["model"], "claude-test")
            self.assertEqual(body["system"], "be careful")
            self.assertEqual(body["max_tokens"], 77)
            self.assertTrue(body["stream"])
            first = body["messages"][0]
            self.assertEqual(first["role"], "user")
            self.assertEqual(first["content"][0]["type"], "image")
            self.assertEqual(first["content"][0]["source"]["media_type"], "image/jpeg")
            self.assertEqual(first["content"][1], {"type": "text", "text": "look"})
            self.assertEqual(body["messages"][1], {"role": "assistant", "content": "ok"})
            self.assertEqual(body["messages"][2], {"role": "user", "content": "next"})

    def test_anthropic_error_event(self):
        def responder(_request):
            return 200, "text/event-stream", [
                sse({"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}})
            ]

        request = ChatRequest(system="", messages=(ChatMessage("user", "hi"),), max_tokens=10)
        with patch.dict(os.environ, NO_PROXY_ENV), LocalModelServer(responder) as server:
            provider = AnthropicProvider("claude-test", base_url=f"{server.url}/v1", api_key="k")
            with self.assertRaises(ProviderError) as ctx:
                list(provider.stream(request))
            self.assertIn("Overloaded", str(ctx.exception))


class GeminiStreamTests(unittest.TestCase):
    def test_stream_and_payload(self):
        def responder(_request):
            return 200, "text/event-stream", [
                sse({"candidates": [{"content": {"parts": [{"text": "hello"}]}}]}),
                sse(
                    {
                        "candidates": [
                            {
                                "content": {"parts": [{"text": " world"}, {"thought": True, "text": "hidden"}]},
                                "finishReason": "STOP",
                            }
                        ],
                        "usageMetadata": {
                            "promptTokenCount": 5,
                            "candidatesTokenCount": 2,
                            "totalTokenCount": 7,
                        },
                    }
                ),
            ]

        image = Image(b"png-bytes", "image/png", "cam")
        request = ChatRequest(
            system="be careful",
            messages=(
                ChatMessage("user", "look", (image,)),
                ChatMessage("assistant", "ok"),
                ChatMessage("user", "next"),
            ),
            max_tokens=55,
            temperature=0.2,
        )
        with patch.dict(os.environ, NO_PROXY_ENV), LocalModelServer(responder) as server:
            provider = GeminiProvider("gemini-test", base_url=f"{server.url}/v1beta", api_key="gemini-secret")
            events = list(provider.stream(request))
            self.assertEqual("".join(event.text for event in events), "hello world")
            usage = Usage()
            finish = None
            for event in events:
                usage.merge(event.usage)
                finish = event.finish_reason or finish
            self.assertEqual((usage.input_tokens, usage.output_tokens, usage.total_tokens), (5, 2, 7))
            self.assertEqual(finish, "stop")
            recorded = server.requests[0]
            self.assertEqual(recorded["path"], "/v1beta/models/gemini-test:streamGenerateContent?alt=sse")
            self.assertEqual(recorded["headers"]["x-goog-api-key"], "gemini-secret")
            body = recorded["body"]
            self.assertNotIn("key", recorded["path"])
            self.assertEqual(body["systemInstruction"], {"parts": [{"text": "be careful"}]})
            self.assertEqual(body["generationConfig"]["maxOutputTokens"], 55)
            self.assertEqual(body["generationConfig"]["temperature"], 0.2)
            first = body["contents"][0]
            self.assertEqual(first["role"], "user")
            self.assertEqual(first["parts"][0], {"text": "look"})
            self.assertEqual(first["parts"][1]["inlineData"]["mimeType"], "image/png")
            self.assertEqual(body["contents"][1], {"role": "model", "parts": [{"text": "ok"}]})
            self.assertEqual(body["contents"][2], {"role": "user", "parts": [{"text": "next"}]})

    def test_blocked_prompt_and_max_tokens_reason(self):
        def responder(_request):
            return 200, "text/event-stream", [
                sse({"promptFeedback": {"blockReason": "SAFETY"}}),
            ]

        request = ChatRequest(system="", messages=(ChatMessage("user", "hi"),), max_tokens=10)
        with patch.dict(os.environ, NO_PROXY_ENV), LocalModelServer(responder) as server:
            provider = GeminiProvider("g", base_url=f"{server.url}/v1beta", api_key="k")
            with self.assertRaises(ProviderError) as ctx:
                list(provider.stream(request))
            self.assertIn("SAFETY", str(ctx.exception))


class DemoProviderTests(unittest.TestCase):
    def _request(self, task, scene="tabletop"):
        adapter = SimAdapter(get_scene(scene), render=False)
        observation = adapter.observe()
        system = build_system_prompt(adapter.describe(), dry_run=False)
        user = initial_user_message(task, observation)
        return ChatRequest(system=system, messages=(ChatMessage("user", user),), max_tokens=100)

    def _state_request(self, task, state, *, holding=None, pose=(0.5, 0.5), gripper="open"):
        adapter = SimAdapter(get_scene("tabletop"), render=False)
        system = build_system_prompt(adapter.describe(), dry_run=False)
        observation = Observation(
            pose=Pose(pose[0], pose[1]),
            gripper=gripper,
            holding=holding,
            state=state,
        )
        user = initial_user_message(task, observation)
        return ChatRequest(system=system, messages=(ChatMessage("user", user),), max_tokens=100)

    def test_english_pick_and_place_plan(self):
        lines = "".join(event.text for event in DemoProvider().stream(self._request("Pick up the red cube and place it in the drop zone."))).splitlines()
        self.assertTrue(any(line.startswith("move_to") for line in lines))
        self.assertIn("gripper close", lines)
        self.assertTrue(all("move_to" in line or line in {"gripper close"} for line in lines[:3]))
        self.assertNotIn("done", " ".join(lines))  # waits for a fresh observation before the next stage

    def test_chinese_task_is_matched(self):
        lines = "".join(event.text for event in DemoProvider().stream(self._request("把红色方块放到投放区"))).splitlines()
        self.assertIn("gripper close", lines)
        moves = [line for line in lines if line.startswith("move_to")]
        self.assertTrue(moves)
        self.assertTrue(any(line.startswith("move_to 0.8") for line in moves))

    def test_navigation_plan_and_corridor_scene(self):
        lines = "".join(
            event.text
            for event in DemoProvider().stream(self._request("Navigate to the charging dock.", "corridor"))
        ).splitlines()
        self.assertTrue(any(line.startswith("move_to") for line in lines))
        self.assertTrue(lines[-1].startswith("done"))
        self.assertIn("charging dock", lines[-1].lower())

    def test_unsupported_task_ends_with_a_say_not_done(self):
        lines = "".join(event.text for event in DemoProvider().stream(self._request("Do a backflip."))).splitlines()
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("say "))
        self.assertNotIn("done", lines[0])

    def test_home_task(self):
        lines = "".join(event.text for event in DemoProvider().stream(self._request("Go home."))).splitlines()
        self.assertEqual(lines[0], "done \"The robot is already at home.\"")

    def test_prefixed_labels_are_matched_by_noun_suffix(self):
        state = {
            "objects": [
                {"id": "bigger_alphabet_soup_1", "label": "bigger alphabet soup", "x": 0.1, "y": 0.2},
            ],
            "zones": [
                {"id": "red_basket_1", "label": "red basket", "x": 0.3, "y": 0.4, "radius": 0.05},
            ],
        }
        request = self._state_request(
            "Pick up the alphabet soup and place it in the basket.",
            state,
        )
        lines = "".join(event.text for event in DemoProvider().stream(request)).splitlines()
        self.assertTrue(any(line.startswith("move_to") for line in lines))
        self.assertIn("gripper close", lines)
        self.assertFalse(any(line.startswith("say") for line in lines))

    def test_put_zone_after_holding_uses_suffix_label(self):
        state = {
            "objects": [
                {"id": "cream_cheese_1", "label": "cream cheese", "x": 0.1, "y": 0.2},
            ],
            "zones": [
                {"id": "akita_black_bowl_1", "label": "akita black bowl", "x": 0.3, "y": 0.4, "radius": 0.025},
            ],
        }
        request = self._state_request(
            "Put the cream cheese in the bowl.",
            state,
            holding="cream_cheese_1",
            gripper="closed",
        )
        lines = "".join(event.text for event in DemoProvider().stream(request)).splitlines()
        self.assertTrue(any(line.startswith("move_to 0.3") for line in lines))
        self.assertIn("gripper open", lines)


class RedactionTests(unittest.TestCase):
    def test_redact_helper_scrubs_known_values_and_patterns(self):
        from rua_lite.redact import redact, scrub

        self.assertEqual(redact("key sk-super-secret-value-123456"), "key [REDACTED]")
        self.assertEqual(redact("here is my custom-value", ["custom-value"]), "here is my [REDACTED]")
        self.assertEqual(redact("Bearer abcdefghijklmnop"), "[REDACTED]")
        payload = {"error": "key sk-super-secret-value-123456", "nested": ["AIza" + "a" * 30]}
        cleaned = scrub(payload)
        self.assertNotIn("sk-super", cleaned["error"])
        self.assertNotIn("AIza", cleaned["nested"][0])


if __name__ == "__main__":
    unittest.main()
