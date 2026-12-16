# Sarvam AI setup

Vaani uses Sarvam for Indian-language speech:

| Use | Model | Endpoint |
| --- | --- | --- |
| Streaming STT (code-mixed) | `saaras:v4`, `mode=codemix` | `wss://api.sarvam.ai/speech-to-text/ws` |
| Streaming TTS | `bulbul:v4-flash` | `wss://api.sarvam.ai/text-to-speech/ws` |
| TTS preview (Voice Playground) | `bulbul:v4-flash` | `POST https://api.sarvam.ai/text-to-speech` |
| Transcript translation (optional) | `mayura:v1` | `POST https://api.sarvam.ai/translate` |

Authentication uses the `Api-Subscription-Key` header. Request and message shapes are contract-tested
against the official `sarvamai` Python SDK (`tests/contract/test_sarvam_contract.py`).

## Steps

1. Create an API key in the Sarvam dashboard.
2. Set it in `.env` (never commit it):
   ```
   SARVAM_API_KEY=...
   STT_PROVIDER=sarvam
   TTS_PROVIDER=sarvam
   ENABLE_TRANSLATION=true        # optional English translation of customer turns
   ```
3. Restart the API. **Integrations** should show Sarvam STT/TTS as *ready*.
4. On **Integrations**, click **Test** on the STT, TTS and Translation panels. Each makes one small real
   request and shows the measured latency.
5. Open **Voice Playground**, pick a language and voice, and press **Preview**. The latency and character
   count shown are measured from the real response.
6. Start a **Browser voice** call in Live Call Studio and speak. Customer audio is resampled to 16 kHz
   PCM16 before it is sent to STT.

## Notes and limits

- Sarvam streaming STT returns a final transcript per speech segment and **no interim partials**. Vaani's
  own VAD handles barge-in and end-of-turn, so turn-taking does not depend on partials.
- TTS is requested at 16 kHz `linear16` and resampled to the transport rate (8 kHz for Exotel by default).
- If Sarvam returns an error, the call does **not** switch to simulation. The error is audited
  (`PROVIDER_ERROR`), TTS is retried once, and an STT stream is reconnected up to three times.
- Costs in Cost Analytics use **placeholder** prices until you enter your contracted Sarvam rates under
  Cost Analytics → Pricing.
