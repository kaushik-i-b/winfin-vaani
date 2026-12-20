# Deployment guide (Indian region)

This guide deploys Vaani on a single VM in an Indian cloud region with Docker Compose. That is enough for
pilots of a few dozen concurrent calls. For larger volumes, see the scaling notes at the end.

**Shortcut:** on a fresh Ubuntu server, `sudo DOMAIN=... EMAIL=... ./scripts/deploy_server.sh` performs
sections 2 and 3 (Docker, secrets in `.env`, start-up, nginx + Let's Encrypt). For Oracle Cloud's free ARM
server, see [DEPLOY_ORACLE.md](DEPLOY_ORACLE.md).

## 1. Infrastructure

| Item | Recommendation |
| --- | --- |
| Region | An Indian region, e.g. AWS `ap-south-1` (Mumbai) / `ap-south-2` (Hyderabad), GCP `asia-south1` (Mumbai) / `asia-south2` (Delhi), Azure Central India. Keep the database, backups, logs and recordings in India. |
| VM | 4 vCPU / 8 GB RAM to start (Ubuntu 24.04 LTS). Run `tests/performance/load_simulation.py` and live pilots to size further. |
| Database | Managed PostgreSQL 16 in the same region (encrypted at rest, automated backups, private network), or the compose `postgres` service for pilots. |
| Network | Public 443 only (TLS edge). Ports 8000/8080 bound to localhost. SSH restricted to your IPs. |
| DNS + TLS | e.g. `vaani.<bank-domain>`, certificate from Let's Encrypt or the bank's CA. Exotel needs a valid public certificate for `wss://`. |

## 2. Install

```bash
sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 nginx certbot python3-certbot-nginx
git clone <your repo> winfin-vaani && cd winfin-vaani
cp .env.example .env && chmod 600 .env
```

Edit `.env`:

- `APP_ENV=production`
- `JWT_SECRET` set to a random string of 48+ characters. The API refuses to start in production with the default.
- `FIELD_ENCRYPTION_KEY` set to a Fernet key (see the command in `.env.example`) to encrypt phone numbers at rest.
- `WEBHOOK_SECRET` set to a random value.
- `DEMO_PASSWORD` changed, or `SEED_DEMO_DATA=false` for a clean tenant.
- `POSTGRES_PASSWORD` set to a strong value, or `DATABASE_URL` pointed at managed PostgreSQL.
- `CORS_ORIGINS=https://vaani.<bank-domain>`.
- Provider keys as needed (see [SARVAM_SETUP.md](SARVAM_SETUP.md), [EXOTEL_SETUP.md](EXOTEL_SETUP.md)).
- `PUBLIC_BASE_URL=https://vaani.<bank-domain>` and `PUBLIC_WEBSOCKET_URL=wss://vaani.<bank-domain>`.
- Keep `ENABLE_REAL_CALLS=false` until the checklist in EXOTEL_SETUP.md is done.

```bash
docker compose up -d --build                 # add --profile temporal / --profile monitoring if wanted
docker compose ps && curl -s localhost:8080/api/health
```

## 3. TLS edge

Copy `infrastructure/nginx/tls-edge.conf.example` to `/etc/nginx/sites-enabled/vaani.conf` and set your
domain. Then run `sudo certbot --nginx -d vaani.<bank-domain>` and `sudo nginx -t && sudo systemctl reload nginx`.
WebSocket upgrade headers and a one-hour read timeout are already in the example.

## 4. Secrets and CI/CD

- Store provider keys and production secrets in a secrets manager (AWS Secrets Manager / GCP Secret
  Manager / Azure Key Vault) and render `.env` at deploy time. Never commit `.env`.
- In GitHub, put deploy credentials in **Environments → production → secrets**. The CI workflow
  (`.github/workflows/ci.yml`) needs no secrets: its tests are offline by design.
- Rotate `JWT_SECRET` (this logs everyone out) and provider keys on a schedule.

## 5. Operations

| Task | How |
| --- | --- |
| Health | `GET /api/health` reports database, Redis, workflow mode, writer queue / pending / dropped and active calls |
| Metrics | Prometheus scrapes `api:8000/metrics` (`--profile monitoring`); nginx blocks `/metrics` publicly |
| Logs | JSON on stdout (`docker compose logs api`); ship them to your SIEM. Transcripts in logs are redacted. |
| Tracing | Set `OTEL_EXPORTER_OTLP_ENDPOINT` to send OpenTelemetry traces |
| Backups | Daily PostgreSQL backups with point-in-time recovery. `audit_events` is append-only; keep backups immutable as well. |
| Migrations | Run automatically on API start (`RUN_MIGRATIONS=true`), or with `docker compose run --rm api migrate` |
| Upgrades | `git pull && docker compose up -d --build`. Live calls finish on the old container only if you drain first: stop starting new calls, wait for **Active Calls** to reach 0, then upgrade. |

## 6. Scaling notes

- In this MVP, live call state lives in the API process that created the call. Run **one API replica**,
  or put a sticky load balancer that routes `/ws/*/{call_id}` to the owning replica. See ROADMAP item 5.
- The event bus relays over Redis, so dashboards connected to any replica see live events.
- PostgreSQL write load is batched. Watch `writer_pending` and `writer_dropped` in `/api/health` and the `winfin_writer_batch_ms` metric.
- Provider latency dominates the voice turn time. Keep the VM in the same region as the provider
  endpoints where possible, and measure it live (Call History → Latency).
