# Performance harness

`load_simulation.py` drives N concurrent **simulated** calls through a running API and reports
API latency, per-turn conversation-engine time (measured), audit-chain integrity and writer queue depth.

It refuses to run against an API that is not in `APP_MODE=simulation`, so it can never place real calls
or consume paid provider quota. Real provider latency (STT/LLM/TTS/telephony) can only be measured on
live calls; those are recorded per turn in `calls.metrics` and shown in Call History once keys are set.

```bash
python tests/performance/load_simulation.py --calls 40 --concurrency 20 --out /tmp/load.json
```

The API applies a per-token rate limit (`RATE_LIMIT_PER_MINUTE`, default 240). For a load run, start the API
under test with a higher limit (e.g. `RATE_LIMIT_PER_MINUTE=6000`); otherwise the harness backs off on 429
and measures the limiter rather than the server. `rate_limited_retries` in the output shows how often that
happened. Results from this environment are in IMPLEMENTATION_STATUS.md.
