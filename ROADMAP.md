# Roadmap

## Next (after live verification)

1. **Live verification** of Sarvam, OpenAI/Gemini and Exotel with allowlisted numbers. Record measured
   P50/P95/P99 per stage (STT final, LLM first token, TTS first audio, end-to-end) in IMPLEMENTATION_STATUS.md.
2. **Pricing:** enter contracted provider rates in Cost Analytics and reconcile estimates with invoices.
3. **Voice tuning per language:** choose Bulbul voices, pace and pronunciation dictionaries for Kannada,
   Gujarati and Marathi lending terms.
4. **Warm transfer:** use an Exotel flow or a contact-centre integration (e.g. a queue the AI hands off
   to with context) instead of the current priority-callback fallback.
5. **Horizontal scaling of media:** run dedicated voice workers with sticky routing by call id. Live call
   state moves to the worker that owns the media socket; the API proxies control and state via Redis.
6. **Knowledge base:** lender-approved FAQ ingestion with versioning and approval workflow, retrieved by
   the `retrieve_product_information` tool (today it serves the product catalogue).

## Later

- CRM/LOS connectors (lead push, disposition sync), DLT-registered SMS follow-ups, and WhatsApp summaries
  with consent.
- Supervisor whisper and barge-in on live phone calls.
- Quality scoring and A/B tests of approved phrasing, with compliance sign-off.
- Data-retention automation (recording deletion after the configured period, transcript minimisation).
- Self-hosted speech and LLM stack: see [docs/SELF_HOSTED_VOICE_ROADMAP.md](docs/SELF_HOSTED_VOICE_ROADMAP.md).
