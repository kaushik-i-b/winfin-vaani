# Self-hosted voice roadmap

Vaani talks to every speech and language model through provider interfaces in
`packages/contracts/src/winfin_contracts/providers.py`:

- `SpeechToTextProvider`
- `TextToSpeechProvider`
- `ConversationModelProvider`
- `TranslationProvider`
- `VoiceActivityProvider`
- `TelephonyProvider`

Adding a self-hosted model means writing one adapter and registering it in
`packages/provider-adapters/src/winfin_providers/registry.py`. The engine, pipeline, audit and dashboard
need no changes.

The following adapters are **reserved and intentionally not implemented** in the MVP. They are listed as
`UNIMPLEMENTED` on the Integrations page. No models were downloaded or run.

| Slot | Candidate | Why | Work required |
| --- | --- | --- | --- |
| STT | AI4Bharat **IndicConformer** | Open Indic ASR covering kn/gu/hi/mr | Streaming wrapper (chunked CTC/RNNT), VAD-driven segmentation, code-mix evaluation |
| STT | **Whisper / faster-whisper** | English and Hindi fallback | Low-latency streaming via VAD chunks; note weaker Kannada/Gujarati/Marathi accuracy |
| TTS | AI4Bharat **Indic Parler-TTS** | Open Indic TTS with voice descriptions | Sentence streaming, speaker consistency, INR/number normalisation |
| LLM | **Qwen** family or other open weights via **vLLM** | Data residency, cost | An OpenAI-compatible vLLM endpoint already works today through `OPENAI_BASE_URL`; a dedicated adapter adds health checks and token accounting |
| All | **WinfinNative** | Winfin's own fine-tuned models | Data collection under consent, evaluation harness, safety review |

## Evaluation before switching

1. A gold set of consented, redacted call audio per language: lending vocabulary, lakh/crore amounts and code-mixing.
2. Metrics: WER/CER per language, amount-extraction accuracy, first-token and first-audio latency
   (P50/P95/P99), barge-in cancel time, MOS-style listening tests for TTS.
3. Shadow mode: run the self-hosted provider alongside the production provider on the same audio and
   compare without speaking its output.
4. Capacity plan: GPU type and count per concurrent call, measured with `tests/performance`.

## Hosting

Run in an Indian region (data residency). Keep inference on a private network next to the API, and keep
the same audit events (`provider`, `model_version`, `duration_ms`) so cost and latency stay comparable.
