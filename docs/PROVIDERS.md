# Providers

All external services sit behind interfaces in `packages/contracts`. Implementations live in
`packages/provider-adapters/src/winfin_providers`. `registry.py` builds them from settings, and
**Integrations** in the console shows each one's status.

The status values are:

- **ready**: configured.
- **missing credentials**: implemented, but needs a key.
- **UNIMPLEMENTED**: an interface placeholder for the self-hosted roadmap.

A real mode (browser voice or phone) whose providers are missing is refused with HTTP 409. It never falls
back to simulation.

| Kind | Provider | Module | Setting | Status in this MVP |
| --- | --- | --- | --- | --- |
| STT | Sarvam Saaras (`saaras:v4`, streaming WebSocket, codemix) | `sarvam.py` | `STT_PROVIDER=sarvam`, `SARVAM_API_KEY` | Implemented; contract-tested against the `sarvamai` SDK models; **live verification pending** |
| STT | AssemblyAI Universal Streaming (English only) | `assemblyai.py` | `STT_PROVIDER=assemblyai`, `ASSEMBLYAI_API_KEY` | Implemented; contract-tested; live pending |
| TTS | Sarvam Bulbul (`bulbul:v4-flash`) | `sarvam.py` | `TTS_PROVIDER=sarvam` | Implemented; contract-tested; live pending |
| Translation | Sarvam translate (customer turns → English) | `sarvam.py` | `ENABLE_TRANSLATION=true` | Implemented; contract-tested; live pending |
| LLM | OpenAI Chat Completions (tools, JSON) | `llm.py` | `LLM_PROVIDER=openai`, `OPENAI_API_KEY`, `OPENAI_MODEL` | Implemented; contract-tested with a mock transport; live pending |
| LLM | Google Gemini (`google-genai`) | `llm.py` | `LLM_PROVIDER=gemini`, `GEMINI_API_KEY`, `GEMINI_MODEL` | Implemented; request types validated against the SDK; live pending |
| LLM | Rules (deterministic templates, no LLM) | `misc.py` | `LLM_PROVIDER=rules` | Implemented and tested; the default for simulation |
| Telephony | Exotel Calls API + AgentStream bidirectional WebSocket | `exotel.py` | `EXOTEL_*`, `ENABLE_REAL_CALLS` | Implemented; contract-tested; **no real call placed yet** |
| Telephony | Browser audio (WebSocket, PCM16) | `misc.py` | none | Implemented; needs STT + TTS keys |
| Telephony | Simulation | `misc.py` | none | Implemented and tested; labelled SIMULATION MODE everywhere |
| VAD | Energy VAD | `vad.py` | `VAD_PROVIDER=energy` | Implemented and tested |
| VAD | Silero VAD (ONNX) | `vad.py` | `VAD_PROVIDER=silero` + `models/silero_vad.onnx` + `onnxruntime` | Implemented; model loading and 8/16 kHz inference checked manually with the official ONNX file (speech detection on real speech not yet verified); the model is not bundled |
| STT / TTS / LLM | IndicConformer, Whisper, Indic Parler-TTS, Qwen, vLLM, Winfin native voice | `misc.py` | none | UNIMPLEMENTED placeholders (see SELF_HOSTED_VOICE_ROADMAP.md) |

## Where the contracts came from

Official documentation hosts could not be reached from the build environment. Request shapes, model ids
and parameters were therefore taken from the **official SDKs and repositories**, which are pinned in
`uv.lock`:

- `sarvamai` for Sarvam.
- `openai` and `google-genai` for the LLMs.
- AssemblyAI's v3 streaming API.
- `github.com/exotel/Agent-Stream` for Exotel.

The contract tests (`tests/contract`) validate requests and responses against those models. Before going
live, re-check the current docs for each provider. Run the **Test** buttons in Integrations and a
playground preview: they make one small real request each and show the measured latency.

## Adding a provider

1. Implement the interface from `winfin_contracts` (e.g. `SpeechToTextProvider`).
2. Register it in `registry.py` under a new setting value.
3. Add a contract test with mocked HTTP (`respx` or `httpx.MockTransport`). Tests must never reach the
   network; `tests/conftest.py` blocks it.
4. Document its status here and in IMPLEMENTATION_STATUS.md.
