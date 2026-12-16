# Implementation status

Last updated: 2026-12-16. Branch `feature/winfin-vaani-mvp`.

Legend: ✅ implemented and tested here · 🟡 implemented and contract-tested; **live verification pending credentials** ·
⏳ partial · ⛔ not implemented (reserved interface / roadmap).

"Tested here" means exercised by the automated suites listed at the end, or by hand in simulation mode
during development. No real paid call or real provider request was made while building this MVP.

## Modes

| Mode | Status | Notes |
| --- | --- | --- |
| A. Simulation | ✅ | 12 scripted scenarios. The real engine, policy gate, audit, reports and dashboard all run. Labelled SIMULATION MODE everywhere. Speech timings are synthetic; engine time is measured. |
| B. Browser voice | 🟡 | Mic capture (AudioWorklet, 16 kHz PCM16, 20 ms frames), gap-free playback with clear on barge-in, and the real full-duplex pipeline. The pipeline is integration-tested with fake STT/TTS. End-to-end use needs `SARVAM_API_KEY`. Without keys the call is refused with 409; it is never simulated. |
| C. Phone (Exotel AgentStream) | 🟡 | Outbound `Calls/connect` with bidirectional streaming, signed status callbacks, an inbound Voicebot URL, media codec (8/16/24 kHz, 320-byte multiples) and `clear` on barge-in. Contract-tested against Exotel's public Agent-Stream reference. Needs an Exotel account with AgentStream enabled, a public WSS host, `ENABLE_REAL_CALLS=true` and allowlisted numbers. |

## Providers

| Provider | Kind | Status | Verified against |
| --- | --- | --- | --- |
| Sarvam `saaras:v4` streaming STT (codemix) | STT | 🟡 | `sarvamai` SDK 0.1.50 models (`AudioMessage`, `SpeechToTextStreamingResponse`) and its query parameters |
| Sarvam `bulbul:v4-flash` (WS streaming + REST) | TTS | 🟡 | `sarvamai` `ConfigureConnection` model and REST request fields |
| Sarvam `mayura:v1` translate | Translation | 🟡 | `sarvamai` text client request fields |
| OpenAI Chat Completions streaming + tools (default `gpt-5.4-mini`) | LLM | 🟡 | `openai` SDK over a mock transport (SSE parsing, tool-call assembly, usage) |
| Google Gemini (default `gemini-2.5-flash`) | LLM | 🟡 | `google-genai` SDK types (`Content`, `Tool`, `GenerateContentConfig`) |
| AssemblyAI Universal Streaming v3 | STT (English) | 🟡 | URL and message contract |
| Exotel AgentStream | Telephony | 🟡 | Request form, Basic auth, region base URLs, media protocol |
| Energy VAD (adaptive) | VAD | ✅ | Used in tests and the browser pipeline |
| Silero VAD (ONNX) | VAD | ⏳ | Adapter implemented. Needs `onnxruntime` (extra `vad`) and the model file; not exercised here. |
| Deterministic rules "LLM" | LLM | ✅ | Default for simulation and `LLM_PROVIDER=rules` |
| IndicConformer, Whisper, Indic Parler-TTS, Qwen, vLLM, Winfin native | — | ⛔ | Reserved interfaces, shown as UNIMPLEMENTED in Integrations. See docs/SELF_HOSTED_VOICE_ROADMAP.md. |

Known provider limitations:

- Sarvam streaming STT returns a final transcript per speech segment and **no interim partials**.
  The UI therefore shows partials only in simulation.
- Exotel AgentStream does not expose a live warm transfer to a human. A "transfer" queues a **priority
  human-executive callback**, and the AI tells the customer so.
- Pipecat 1.18 was used only as a protocol reference. The pipeline is Vaani's own (`packages/voice-core`).
- Docs hosts `docs.sarvam.ai` and `developer.exotel.com` were not reachable from the build environment.
  Contracts were taken from the official SDKs and Exotel's public GitHub reference instead.

## Conversation and business logic

| Capability | Status |
| --- | --- |
| 15-stage hybrid state machine (introduction → closure) | ✅ |
| AI disclosure first, in every language; disclosure cannot be interrupted (barge-in deferred) | ✅ |
| Explicit language selection, automatic ID, mid-call switching, code-mixed and romanised Hindi | ✅ |
| Lakh/crore parsing (digits and number words) in kn/gu/hi/mr/en; spoken amounts in each language | ✅ |
| Field provenance: declared / verified / calculated / preliminary / formal approval; corrections with history | ✅ |
| Deterministic tools: EMI, total interest/repayment, FOIR, preliminary eligibility, balance-transfer comparison, product info | ✅ |
| Objection handling (rate, competitor, existing loan, credit score, not interested), FAQ (documents, rate, "how did you get my number", "is this genuine") | ✅ |
| Callbacks with IST time parsing (today/tomorrow/day after; morning/evening), human-transfer requests, opt-out with immediate suppression | ✅ |
| Policy gate on every AI sentence: no guarantees, rates within the product band, no credential requests, no impersonation, no invented discounts, no technical leaks | ✅ |
| PII/credential redaction from transcripts, logs and LLM requests (OTP, PIN, CVV, card, Aadhaar, PAN, phone) | ✅ |
| LLM timeout/first-token timeout → audited PROVIDER_ERROR and recovery with approved wording | ✅ (S12, tests) |
| 10 fictional products from 6 fictional lenders, versioned editing with band validation | ✅ |

## Platform

| Capability | Status |
| --- | --- |
| Hash-chained audit (37 event types), DB-level append-only trigger, verify, JSON/CSV export | ✅ |
| Consent, suppression/DND, calling window (IST), daily and weekly frequency caps, allowlist for real calls | ✅ |
| RBAC (admin, supervisor, operator, compliance officer, viewer), JWT, login rate limiting | ✅ |
| Tenant isolation on all call, customer and report endpoints | ✅ (tested) |
| Post-call report: summary, requirements, eligibility, objections, questions asked/unanswered, follow-ups, speaking time, talk ratio, interruptions, language distribution, latency P50/P95/P99, cost, compliance findings; JSON/CSV/PDF | ✅ |
| Recording playback (proxied from Exotel, permission-gated, access audited) | 🟡 needs a real recorded call |
| Campaigns: CSV import with consent evidence, dedupe, suppression; simulation runs; phone runs need `ENABLE_BULK_CALLS` | ✅ simulation · 🟡 phone |
| Cost analytics: per-provider usage × versioned price table (placeholders until you enter contracted rates) | ✅ (estimates only) |
| Temporal post-call workflow (in-process fallback, shown in `/api/health`) | ⏳ worker and workflow implemented; not run against a Temporal server here |
| Prometheus metrics, OpenTelemetry tracing hooks, JSON logs, security headers | ✅ |
| Docker images and Compose (postgres, redis, api, web/nginx; optional temporal, prometheus) | see "Container build" below |
| GitHub Actions CI (lint, tests, web build, Playwright, docker smoke) | written; runs once the repo is on GitHub |

## Dashboard (apps/web)

All 18 modules are implemented and render without console errors (Playwright). The priority modules are
complete: Live Call Studio (3 columns, live waveform, transcript with translation, source-linked extraction,
operator controls, and an expandable audit console with filters, search, JSON inspector and export), Voice
Playground (voices, languages, custom text, speed, mic test, compare, currency/multilingual samples,
measured latency and estimated cost when a TTS key is set), Call History with post-call intelligence,
Audit Explorer, and Integrations. Responsive at 1600 / 1366 / 1024 / 390 px.

## Test results (this environment)

| Suite | Result |
| --- | --- |
| `ruff check apps packages tests` | clean |
| `pytest` (unit 340 · contract 30 · integration 29) | 399 passed |
| Playwright (`apps/web/e2e`, desktop + mobile, simulation only) | 7 passed |
| `tsc --noEmit` + `vite build` | pass |
| Load harness (`tests/performance/load_simulation.py`) | 3 runs × 40 simulated calls at concurrency 20: 120/120 completed, 120/120 audit chains valid, 120/120 reports, 0 dropped writes, identical dispositions every run (see below) |

## Load harness (simulation; measured on this 4-vCPU dev container, single API process)

Command: `python tests/performance/load_simulation.py --calls 40 --concurrency 20` against an API started with
`RATE_LIMIT_PER_MINUTE=6000` (the default 240/min per token would throttle the harness, not the server).

| Metric | Run 1 | Run 2 | Run 3 |
| --- | --- | --- | --- |
| Wall time for 40 calls + reports | 13.2 s | 11.2 s | 10.7 s |
| Create-call API latency p50 / p95 | 988 / 1628 ms | 364 / 552 ms | 324 / 471 ms |
| Conversation-engine time per turn p50 / p95 / p99 | 17.6 / 60.8 / 97.2 ms | 16.2 / 61.4 / 130.9 ms | 16.6 / 80.8 / 138.3 ms |
| Peak writer backlog (items) | 3694 | 2690 | 2598 |

These measure the platform's own overhead only. Speech timings in simulation are synthetic, and the
STT/LLM/TTS/telephony latency that dominates a real voice turn can only be measured on live calls.

Defects the harness found and that are now fixed, with regression tests:
- **Audit sequence collision.** Post-call steps continued the audit chain from the DB while in-call events
  were still being written, so sequence numbers collided and events were dropped. `PersistenceWriter.flush`
  now tracks pending items per call, including in-flight batches and the untagged `custom` updates.
- **Report missing the disposition.** The final Call-row update was not awaited before report generation.
- **Lost customer turn on immediate barge-in.** If an interruption cancelled the reply task before it
  started, the customer's words were never processed. `ConversationEngine.ingest()` now commits the turn
  outside the cancellable `speak()` task, in both the voice pipeline and the simulator.
- **Writer throughput.** Removed a per-event lookup that forced an autoflush, and the writer no longer
  sleeps between batches while a backlog exists. New metrics: `winfin_writer_batch_ms` and
  `winfin_writer_batch_items`. `/api/health` reports `writer_pending` and `writer_dropped`.

## Pending live verification

1. Sarvam STT/TTS/translation with a real key (latency, Kannada/Gujarati/Marathi voice quality, codemix accuracy).
2. OpenAI or Gemini phrasing quality and first-token latency in Indian languages.
3. Exotel AgentStream end to end on an allowlisted handset: connect, media at 8 kHz, `clear` on barge-in,
   status callbacks, recording URL and playback.
4. Browser voice end to end with real STT/TTS, including echo behaviour on laptop speakers.
5. Temporal worker against a Temporal server (`docker compose --profile temporal up`).
6. Provider pricing: replace placeholder prices with contracted rates; reconcile estimates with invoices.
