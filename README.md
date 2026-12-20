# Winfin Vaani

**Multilingual AI voice sales platform for Indian banks and NBFCs.** Built by Winfin Technologies.

Vaani holds natural loan-sales conversations in **Kannada, Gujarati, Hindi, Marathi and Indian English**,
including code-mixed speech and lakh/crore amounts. It discloses that it is an AI at the start of every
call, qualifies the customer, gives indicative EMIs from deterministic calculators, handles objections,
books callbacks or hands over to a human, and writes a tamper-evident audit trail of every step.

The web console shows each conversation live: transcript, extracted facts linked to what the customer
said, every AI action, policy checks and provider timings.

> **Status:** MVP. Simulation mode works end to end with no credentials. Real-provider integrations
> (Sarvam, OpenAI, Gemini, Exotel, AssemblyAI) are implemented and contract-tested; **live verification
> is pending credentials**. See [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

## What is in the box

| Area | Summary |
| --- | --- |
| Conversation engine | 15-stage hybrid state machine. Deterministic tools compute EMI, FOIR and eligibility. Approved templates in 5 languages cover every compliance-critical line. An optional LLM only phrases flexible sentences, and every sentence passes a policy gate before it is spoken. |
| Voice pipeline | Full-duplex and transport-agnostic. Streaming STT, VAD, barge-in with measured cancellation, paced playback, a protected AI disclosure, backpressure, and provider failure recovery. |
| Modes | **A. Simulation** (scripted customers, real engine, labelled SIMULATED). **B. Browser voice** (microphone in the console). **C. Phone** (Exotel AgentStream, allowlisted numbers only). |
| Compliance | Consent and suppression checks before every call. Calling window, frequency caps and DND. PII and credential redaction (OTP, PIN, CVV, card, Aadhaar, PAN). No guarantee or impersonation wording. Recording only with consent. |
| Audit | Append-only, hash-chained events per call session (SHA-256). A database trigger blocks UPDATE, DELETE and TRUNCATE. Verify and export from the console. |
| Console | React + Salt DS. 18 modules: Live Call Studio, Voice Playground, Call History with post-call intelligence, Audit Explorer, Integrations, Compliance, Cost Analytics, Campaigns and more. |
| Ops | Docker Compose, nginx (HTTPS/WSS edge example), Prometheus `/metrics`, OpenTelemetry, JSON logs, optional Temporal workflows, GitHub Actions CI. |

## Quick start (Docker, simulation mode, no keys)

```bash
cp .env.example .env
docker compose up --build
```

Open <http://localhost:8080> and sign in as `admin@winfin.demo` with the `DEMO_PASSWORD` from `.env`
(default `Vaani@2026`; change it). Go to **Live Call Studio**, pick a scenario and press **Start call**.

Demo users: `admin@`, `supervisor@`, `operator@`, `compliance@`, `viewer@` on `winfin.demo`.

If Docker Hub rate-limits base-image pulls, set `PYTHON_IMAGE`, `NODE_IMAGE`, `NGINX_IMAGE`,
`POSTGRES_IMAGE` and `REDIS_IMAGE` to a mirror (for example `mirror.gcr.io/library/python:3.12-slim`).

## Local development

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/), Node 22, PostgreSQL 16, and optionally Redis.

```bash
uv sync                                   # backend + dev tools
(cd apps/api && uv run alembic upgrade head)
uv run uvicorn winfin_api.main:app --reload --port 8000
```

```bash
cd apps/web && npm ci && npm run dev      # http://localhost:5173 (proxies /api and /ws to :8000)
```

API docs are served at <http://localhost:8000/api/docs>.

## Tests

```bash
uv run ruff check apps packages tests
uv run pytest -q                          # unit + contract + integration (needs the test DB below)
```

The integration tests use a separate database:
`createdb winfin_vaani_test && (cd apps/api && DATABASE_URL=postgresql+asyncpg://…/winfin_vaani_test uv run alembic upgrade head)`.
The suite **blocks all external network access**, so it can never reach a paid provider or place a call.

```bash
cd apps/web && E2E_BASE_URL=http://127.0.0.1:5173 npm run test:e2e   # Playwright, simulation only
uv run python tests/performance/load_simulation.py --calls 40 --concurrency 20
```

## Going live

1. **Sarvam:** set `SARVAM_API_KEY`, then test it under **Integrations → Test**. See [docs/SARVAM_SETUP.md](docs/SARVAM_SETUP.md).
2. **LLM (optional):** set `OPENAI_API_KEY` or `GEMINI_API_KEY`, or use `LLM_PROVIDER=rules` for templates only.
3. **Browser voice:** with STT and TTS keys set, choose **Browser voice** in Live Call Studio.
4. **Phone:** configure Exotel, the public HTTPS/WSS URLs, `ALLOWED_TEST_NUMBERS` and
   `ENABLE_REAL_CALLS=true`. See [docs/EXOTEL_SETUP.md](docs/EXOTEL_SETUP.md).
5. **Deploy in India:** on a free Oracle Cloud ARM server, follow [docs/DEPLOY_ORACLE.md](docs/DEPLOY_ORACLE.md) (one command: `scripts/deploy_server.sh`). For any other cloud, see [docs/DEPLOYMENT_INDIA.md](docs/DEPLOYMENT_INDIA.md).

Real modes never fall back to simulation. If a provider is missing, the call is refused (HTTP 409) and
the reason is shown.

## Repository layout

```
apps/api               FastAPI app: routers, services (calls, simulator, reports, campaigns, workflows), DB models, migrations
apps/web               React + TypeScript + Vite console (Salt DS, TanStack Query, Zustand, ECharts) and Playwright e2e
apps/workflow-worker   Temporal worker (post-call report workflow)
apps/voice-worker      Reserved entrypoint; media is served by the API process in this MVP (see ROADMAP)
packages/contracts           Event, provider and language contracts
packages/conversation-engine State machine, NLU, approved templates, tools, LLM orchestration
packages/voice-core          Full-duplex voice pipeline
packages/provider-adapters   Sarvam, OpenAI, Gemini, AssemblyAI, Exotel, VAD
packages/financial-tools     EMI / FOIR / eligibility, Indian number formatting and parsing
packages/compliance-engine   PII redaction, policy gate, calling eligibility
packages/audit-engine        Hash chain and verification
infrastructure/              Dockerfiles, nginx, Prometheus
tests/                       unit, contract, integration, performance
docs/                        Setup, deployment, compliance, troubleshooting, roadmap
```

## Documentation

- [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md): what works, what is verified, and what is pending
- [ROADMAP.md](ROADMAP.md) and [docs/SELF_HOSTED_VOICE_ROADMAP.md](docs/SELF_HOSTED_VOICE_ROADMAP.md)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/PROVIDERS.md](docs/PROVIDERS.md)
- [docs/SARVAM_SETUP.md](docs/SARVAM_SETUP.md), [docs/EXOTEL_SETUP.md](docs/EXOTEL_SETUP.md)
- [docs/DEPLOY_ORACLE.md](docs/DEPLOY_ORACLE.md), [docs/DEPLOYMENT_INDIA.md](docs/DEPLOYMENT_INDIA.md), [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)
- [docs/COMPLIANCE.md](docs/COMPLIANCE.md)

## Important notices

- All lenders, products, customers and phone numbers in the demo data are **fictional**.
- Indicative EMIs and eligibility are **calculations on customer-declared data**. They are not loan
  offers, sanctions or approvals; the lender decides.
- Prices in Cost Analytics are **placeholders** until you enter your contracted rates. Costs are estimates,
  never invoices.
- Vaani does not claim regulatory certification. See [docs/COMPLIANCE.md](docs/COMPLIANCE.md) for the
  controls implemented and the responsibilities that stay with the deploying institution.
