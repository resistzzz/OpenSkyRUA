# Model providers

OpenSkyRUA needs only a streaming text response. It does not require function
calling, tool-use APIs, or a vendor SDK. A provider string looks like
`vendor:model`; for example `openai:YOUR_MODEL` or
`openrouter:vendor/model-name`.

## Supported providers

| Provider string | Endpoint / default base URL | Key environment variable(s) |
|---|---|---|
| `openai:MODEL` | `https://api.openai.com/v1` Chat Completions | `OPENAI_API_KEY` |
| `openrouter:MODEL` | `https://openrouter.ai/api/v1` | `OPENROUTER_API_KEY` |
| `deepseek:MODEL` | `https://api.deepseek.com` Chat Completions | `DEEPSEEK_API_KEY` |
| `anthropic:MODEL` | `https://api.anthropic.com/v1/messages` | `ANTHROPIC_API_KEY` |
| `gemini:MODEL` | `https://generativelanguage.googleapis.com/v1beta` | `GEMINI_API_KEY` or `GOOGLE_API_KEY` |
| `ollama:MODEL` | `http://127.0.0.1:11434/v1` | optional `OLLAMA_API_KEY` |
| `lmstudio:MODEL` | `http://127.0.0.1:1234/v1` | no key required |
| `vllm:MODEL` | `http://127.0.0.1:8000/v1` | optional `VLLM_API_KEY` |
| `openai-compatible:MODEL` | your own base URL | optional `RUA_LITE_API_KEY` |
| `demo` (or `demo:auto`) | offline scripted planner, no network | none |

- `openai-compatible` needs `--base-url` or `RUA_LITE_BASE_URL`; the URL should
  include the version path, e.g. `http://localhost:8000/v1`.
- Other providers accept `--base-url` to override the default. Include the
  version path: for example `http://localhost:11434/v1` for Ollama.
- `--api-key-env NAME` reads a key from a different environment variable for
  any provider. If the variable is missing, startup fails clearly.
- Aliases: `openai_compatible`/`openai-compat` → `openai-compatible`,
  `lm-studio` → `lmstudio`, `google` → `gemini`, `fake` → `demo`.

## Common request behavior

- **Streaming:** every provider uses an SSE stream. Text deltas are passed to
  the engine as they arrive; line commands execute as complete lines arrive.
- **No vendor SDKs:** requests use the Python standard library's `urllib`.
  OpenSkyRUA has no third-party runtime dependencies.
- **Prompts:** the system message is the robot spec and safety/grammar prompt.
  Conversation messages are plain user/assistant text in the order produced by
  the engine.
- **Images:** with `--vision`, the newest user message's frames are sent using
  each provider's image format. Older images are not resent. Without
  `--vision`, no image is sent even if the adapter produced one.
- **Temperature:** omitted unless `--temperature` is passed, so reasoning
  models that reject a fixed temperature are not forced to accept one.
- **Output limit:** `--max-tokens` (default 512) is sent per request. Long
  multi-step plans may need a larger value.
- **No automatic retries:** model requests are not retried, because retrying a
  generate call after a partial stream could duplicate a command. If a request
  fails, start the run again.
- **Usage:** prompt/completion tokens are recorded when the provider reports
  them. They are aggregated in `summary.json` and shown by `rualite replay`.

## Live mode and request concurrency

Every provider above can be used by `rualite live`. The Live runtime still
calls the provider through the same `provider.stream(request)` chat interface,
but it may abandon a generation and start another request when the operator
steers. The old request may remain open and its later output is ignored.

For the built-in providers this is safe: each `stream()` call creates its own
HTTP request/response objects, so there is no shared per-request state. A custom
provider used with a Live session should likewise be safe to call from more
than one thread. It should also accept that its iterator can be abandoned
before it ends; OpenSkyRUA stops consuming it but cannot always force the remote
service to close the HTTP response.

The provider boundary is request/response. A chat completion cannot receive
observations or steering text while it is generating. The Live runtime's
full-duplex behavior is at the harness level: continuous sampling, streaming
command execution, and interruptible generations. True token-level realtime
input would require a provider connector built on a realtime API; one is not
included yet. See [live.md](live.md).

Because steering starts a new provider request, it can incur extra tokens and
charges. Interrupted turns are counted in `turns`; any usage the provider
reports before the interruption is aggregated when it is available.

## Provider-specific details

### OpenAI-compatible family

This one adapter serves `openai`, `openrouter`, `deepseek`, `ollama`,
`lmstudio`, `vllm`, and `openai-compatible`.

- The request is always `POST {base_url}/chat/completions` with `stream: true`.
- For `openai`, the output limit field is `max_completion_tokens` and
  `stream_options.include_usage` is requested. Other vendors use `max_tokens`
  and no stream options; OpenRouter also requests usage. (This split reflects
  difference between the OpenAI endpoint and generic compatible servers.)
- OpenRouter requests also send an `X-Title: OpenSkyRUA` header.
- Images are sent as `image_url` content parts with `data:` URLs.
- If an endpoint returns an SSE `error` object, the run fails with that message.
  If it returns non-2xx, the status and a bounded, redacted error body are shown.
- `openai-compatible` with an API key sends `Authorization: Bearer ...`; if you
  leave the key unset, no Authorization header is sent.
- `deepseek` uses the same Chat Completions shape and `/chat/completions` path
  under `https://api.deepseek.com`. The API key is read from
  `DEEPSEEK_API_KEY`.
  - The registry name `DeepSeek-V4.1-Flash` corresponds to the API model id
    `deepseek-flash`. OpenSkyRUA accepts either string; for example
    `deepseek:DeepSeek-V4.1-Flash` normalises to `deepseek:deepseek-flash`.
  - The API is OpenAI-compatible; OpenSkyRUA sends `max_tokens` and does not
    depend on extra reasoning parameters. Reasoning output, if any, is not
    treated as commands.
  - A direct check with DeepSeek-V4.1-Flash (`deepseek-flash`) accepted an image
    in the standard `image_url` payload and answered a question about a rendered
    LIBERO frame ([check artifact](../benchmarks/libero/results/deepseek-v4.1-flash-image-spot-check.json)).
    `--vision` uses that same payload; `--vision` was off for the reported
    benchmark runs. A deployment/model variant that rejects images should be
    used with `--vision` off.

### Anthropic

- `POST {base_url}/messages` with `anthropic-version: 2023-06-01`.
- Images are base64 content blocks before the text block for that message.
- `max_tokens` is mandatory and always sent.
- Text arrives in `content_block_delta` events. `message_start` supplies input
  tokens; `message_delta` supplies output tokens and the stop reason.
  `max_tokens` maps to finish reason `length`; `end_turn` and `stop_sequence`
  map to `stop`.

### Gemini

- `POST {base_url}/models/{model}:streamGenerateContent?alt=sse`.
- The key is sent as the `x-goog-api-key` header, not in the URL query string.
- Assistant messages map to role `model`; images are `inlineData` parts.
- `MAX_TOKENS` maps to finish reason `length`, `STOP` to `stop`. Prompt block
  reasons raise a provider error.
- Text parts marked as thoughts are ignored.

### Offline demo provider

`demo` is a deterministic scripted planner, not a language model. It reads the
same robot-spec and observation blocks that a real model receives and emits a
valid plan for simple planar pick-and-place, navigation-to-zone, and home tasks
using the simulator schema (`objects`, `zones`, `pose`, `gripper`, `holding`).
It understands simple English and Chinese phrasings for the built-in scenes
well enough for the demo. It is not a general planner and should not be used
for real robot tasks. It makes no network requests.

## Configuration examples

```bash
# OpenAI
export OPENAI_API_KEY=...
rualite run "Pick up the red cube." --provider openai:YOUR_MODEL --live

# DeepSeek (V4.1 Flash's API id is deepseek-flash)
export DEEPSEEK_API_KEY=...
rualite run "Pick up the red cube." --provider deepseek:deepseek-flash --live

# Anthropic
export ANTHROPIC_API_KEY=...
rualite run "Go to the charging dock." --provider anthropic:YOUR_MODEL --scene corridor

# Gemini
export GEMINI_API_KEY=...
rualite run "Pick up the red cube." --provider gemini:YOUR_MODEL --live --vision

# Local OpenAI-compatible server
rualite run "Pick up the red cube." \
  --provider openai-compatible:my-local-model \
  --base-url http://127.0.0.1:8000/v1

# Key stored under a different variable name
rualite run "Pick up the red cube." \
  --provider openai:YOUR_MODEL --api-key-env MY_TEAM_KEY
```

Always start with a dry run when a new model or robot is involved:

```bash
rualite run "Pick up the red cube." --provider openai:YOUR_MODEL
```

The run ends after the first plan, shows what passed or was refused, and sends
no actuator command.

## Model choice tips

- OpenSkyRUA works best when the model follows a strict line grammar. A model
  with strong instruction following and enough context for the observation
  JSON is a good fit.
- Vision models are optional. Use `--vision` when your model accepts images;
  the simulator supplies a top-down frame, and robot adapters can supply a
  compressed camera image. The text observation and ASCII view still work
  without images.
- Very small local models may narrate instead of replying with lines. The
  engine retries once, then returns `no_action`; a better prompt or model is
  usually the fix.
- Tool-calling support is not required and tool calls are not parsed. The
  provider adapters read normal text deltas only.

## Keys and privacy

- Keys are read from environment variables when a provider is built. They are
  not written to files, prompts, or logs by OpenSkyRUA.
- Provider error text is scrubbed for common credential shapes and known key
  values before it reaches the terminal or telemetry event log.
- `rualite doctor --provider ... --probe` sends one tiny request to verify
  connectivity and may consume a few tokens. Without `--probe`, doctor does not
  contact the network.

## Troubleshooting

| Symptom | What to check |
|---|---|
| `no API key found` | Set the listed environment variable or pass `--api-key-env` |
| `HTTP 401` / `403` | Key, provider account, base URL, and model access |
| `HTTP 404` | Model name and base URL (include the correct version path) |
| `no command lines were found` | Model did not follow the grammar; try a stronger model or restart the run |
| `the model did not produce any usable commands` | Same as above after one retry |
| `stream timed out` | `--http-timeout`, provider load, network, or a long-running reasoning response |
| Empty token counts in replay | The provider did not send usage information, or the run ended before the final usage chunk |

Run `rualite doctor --provider VENDOR:MODEL` first; add `--probe` once you
want a live connectivity test.
