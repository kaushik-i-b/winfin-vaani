# Troubleshooting

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| Starting a browser-voice or phone call returns **409** | STT/TTS/LLM/telephony provider not configured | Open **Integrations**; set the missing keys in `.env` and restart. Vaani never falls back to simulation. |
| Phone call refused with **422** and a list of failed checks | Calling eligibility failed (consent, window, suppression, allowlist, `ENABLE_REAL_CALLS`) | Read the failed checks in the response or the audit log. See [COMPLIANCE.md](COMPLIANCE.md). |
| Phone call refused with **403** | User lacks `calls:real` | Use an admin or supervisor account, or grant the permission under Administration. |
| API exits with `JWT_SECRET must be set in production` | `APP_ENV=production` with the default secret | Set a strong `JWT_SECRET`. |
| `FIELD_ENCRYPTION_KEY is required in production` | No Fernet key | Generate one (command in `.env.example`). Never change it after data exists, or phone numbers cannot be decrypted. |
| Login returns **429** | Login is rate limited (10/min per client) | Wait a minute. |
| Live Call Studio shows no events | WebSocket blocked by a proxy | Check that the proxy forwards `Upgrade`/`Connection` headers for `/ws/` (see `infrastructure/nginx`) and that its read timeout is ≥ 1 h. |
| Exotel connects but there is silence | Wrong sample rate, or the stream URL is not reachable over `wss://` | `EXOTEL_SAMPLE_RATE` must match the applet setting. The stream URL needs a public TLS certificate. See [EXOTEL_SETUP.md](EXOTEL_SETUP.md). |
| Exotel status webhook returns **403** | Signature/token mismatch | Callback URLs are signed per call with `WEBHOOK_SECRET`; calls placed before a secret change will fail verification. Check that the URL was not altered by a proxy. |
| Sarvam STT returns nothing for short replies | Segment too short or VAD threshold too high | The energy VAD adapts to background noise; in noisy settings switch to `VAD_PROVIDER=silero` (`scripts/fetch_silero_vad.sh`, `pip install onnxruntime`). |
| TTS sounds clipped at the start | Barge-in triggered by echo | Use headphones for browser voice. On phone calls, the grace window after playback start absorbs the echo. |
| Call ends as `technical_failure` | A provider error or exception in the call | Call record → Audit shows `PROVIDER_ERROR` with the component and details. The API logs have the stack trace. |
| `/api/health` shows `writer_pending` growing or `writer_dropped` > 0 | Database slow or unreachable | Check PostgreSQL connectivity and disk space. Events stay queued in memory until written. |
| `/api/health` shows `workflows: in-process` (or `TEMPORAL UNREACHABLE`) | `TEMPORAL_ADDRESS` empty or unreachable | Expected for development. For durable workflows, start `--profile temporal` and set `TEMPORAL_ADDRESS=temporal:7233`. |
| Audit chain shows **broken** | An audit row was altered outside the API (e.g. a restore from a partial backup) | Investigate immediately: the append-only trigger blocks updates through SQL, so a break means a restore or a superuser change. |
| `docker compose build` fails pulling images | Registry rate limits | Point `PYTHON_IMAGE`, `NODE_IMAGE`, `NGINX_IMAGE`, `POSTGRES_IMAGE` and `REDIS_IMAGE` at a mirror (e.g. `mirror.gcr.io/library/...`). |
| Tests fail with `external network access blocked in tests` | A test tried to reach the network | This is intended: tests must use mocks (`respx` / `httpx.MockTransport`). |
