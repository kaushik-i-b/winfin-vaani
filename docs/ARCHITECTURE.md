# Architecture

Vaani is a **modular monolith**: one deployable backend with strict package boundaries, so parts (media,
workflows) can be split out later without rewriting.

```
           Browser console (React + Salt DS)                     Phone (Exotel AgentStream)
             │ REST /api   │ WS /ws/calls, /ws/live    │ WS /ws/voice        │ WS /ws/exotel (PCM16 8/16/24k)
             ▼             ▼                           ▼                     ▼
 ┌──────────────────────────── FastAPI (apps/api) ───────────────────────────────────────────┐
 │ routers ─► CallManager ─► LiveCall ─┬─► VoicePipeline (packages/voice-core)               │
 │                                    │     VAD ─► STT stream ─► engine.respond ─► TTS ─► out │
 │                                    │     barge-in: cancel task + transport.clear()          │
 │                                    ├─► ConversationEngine (packages/conversation-engine)    │
 │                                    │     NLU ─► state machine ─► tools ─► templates/LLM      │
 │                                    │     ─► policy gate (compliance-engine) per sentence    │
 │                                    └─► emit(AuditEvent) ─► AuditChain.seal (hash chain)     │
 │                                              │                                              │
 │                         EventBus (in-proc + optional Redis relay) ──► WebSocket subscribers  │
 │                         PersistenceWriter (async batches) ─────────► PostgreSQL             │
 │ WorkflowDispatcher ─► Temporal (if configured) or in-process ─► post-call report            │
 └──────────────────────────────────────────────────────────────────────────────────────────┘
```

## Key decisions

- **The audio path never waits on the database.** Events are sealed into the hash chain in memory and
  written in batches by `PersistenceWriter`.
- **Deterministic where it matters.** Numbers, eligibility, consent and compliance lines come from tools
  and approved templates. The LLM, when enabled, only phrases flexible sentences, sees redacted text, and
  every sentence it produces passes the same policy gate. If it fails or times out, an approved template
  is used and a `PROVIDER_ERROR` is audited.
- **No silent fallback.** Real modes require ready providers and otherwise return 409. Simulation is a
  separate, labelled mode. Simulated timings are flagged and kept apart from real metrics in analytics.
- **Audit integrity.** Each session's events form a SHA-256 chain over canonical JSON
  (`prev_hash + body`). PostgreSQL triggers make `audit_events` append-only. Verification runs on demand
  and inside every report.
- **Per-call isolation.** Each call has its own pipeline, queues and engine state. The input queue is
  bounded and drops the oldest frames under backpressure (counted in usage).

## Data model (main tables)

| Area | Tables |
| --- | --- |
| Tenancy and access | `tenants`, `users`, `roles`, `permissions`, `role_permissions` |
| Customers | `customers` (phone encrypted + hashed), `consent_records`, `suppression_list`, `leads` |
| Products and agents | `loan_products`, `loan_product_versions`, `ai_agents`, `voice_profiles` |
| Calls | `calls`, `call_sessions`, `conversation_turns`, `transcripts`, `extracted_entities`, `customer_corrections`, `tool_executions`, `policy_evaluations`, `callbacks`, `call_recordings`, `call_reports` |
| Audit | `audit_events` (append-only) |
| Cost | `provider_usage`, `provider_pricing` (versioned) |
| Campaigns | `campaigns`, `campaign_leads` |
| Settings | `application_settings` |

Migrations live in `apps/api/migrations` (Alembic).
