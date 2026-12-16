# Exotel AgentStream setup (real phone calls)

Vaani connects phone calls to its voice pipeline with Exotel's bidirectional media streaming
(AgentStream / Voicebot). The integration was built from Exotel's public reference
(github.com/exotel/Agent-Stream) and is contract-tested. **Live verification is pending an Exotel
account with AgentStream enabled.**

## How a call flows

```
Console "Start call" (Phone, allowlisted number, operator confirmation)
  → POST https://api.in.exotel.com/v1/Accounts/{sid}/Calls/connect.json  (Basic auth key:token)
       From=<customer>  CallerId=<ExoPhone>  StreamType=bidirectional
       StreamUrl=wss://<public-host>/ws/exotel/<call_id>?token=<signed>&sample-rate=8000
       StatusCallback=https://<public-host>/api/webhooks/exotel/status/<call_id>?sig=<hmac>
       StatusCallbackEvents[]=answered, terminal · Record · TimeLimit
  ← Exotel dials the customer; on answer it opens the WebSocket:
       connected → start (stream_sid, call_sid, media format) → media (base64 PCM16) … → stop
  → Vaani sends: media (PCM16 in 320-byte multiples), mark, clear (on barge-in)
  → Closing the WebSocket ends the call.
```

## Prerequisites

- An Exotel account (India region) with **AgentStream / Voicebot streaming enabled**. Ask Exotel support
  to enable it if it is not visible.
- An ExoPhone for the caller ID, with the KYC and DLT/telemarketing registrations that apply to your use.
- A public host with a valid TLS certificate, reachable by Exotel for `wss://` and `https://`
  (see [DEPLOYMENT_INDIA.md](DEPLOYMENT_INDIA.md) and `infrastructure/nginx/tls-edge.conf.example`).
- Sarvam (STT/TTS) configured. A phone call needs real STT and TTS.

## Configuration

```
EXOTEL_ACCOUNT_SID=...
EXOTEL_API_KEY=...
EXOTEL_API_TOKEN=...
EXOTEL_CALLER_ID=0XXXXXXXXXX          # your ExoPhone
EXOTEL_REGION=in                      # api.in.exotel.com (use sg for api.exotel.com)
EXOTEL_SAMPLE_RATE=8000               # 8000 | 16000 | 24000
PUBLIC_BASE_URL=https://vaani.example.in
PUBLIC_WEBSOCKET_URL=wss://vaani.example.in
WEBHOOK_SECRET=<random 32+ chars>
ALLOWED_TEST_NUMBERS=+9198XXXXXXXX    # only these numbers can be dialled
ENABLE_REAL_CALLS=true
ENABLE_RECORDING=false                # true only with customer recording consent
```

Keep `ENABLE_BULK_CALLS=false` until single calls are verified.

## Safety gates (all must pass before Vaani dials)

1. `ENABLE_REAL_CALLS=true`, and the user has the `calls:real` permission (admin/supervisor).
2. The operator ticks the confirmation in Live Call Studio (`confirm_real_call=true`).
3. The number is in `ALLOWED_TEST_NUMBERS`.
4. The customer has active consent for the purpose, is not suppressed or on DND, is inside the calling
   window (IST), and is under the daily and weekly attempt caps.
5. Exotel, STT, TTS and the public URLs are configured. Otherwise the API returns 409 and nothing is dialled.

## Inbound calls

1. In the console, open **Integrations → Infrastructure & flags → Generate Exotel inbound stream URL**
   (admin only; or call `GET /api/telephony/inbound-url`) to get the inbound stream URL. It contains a signed token valid for 180 days.
2. In Exotel, create a call flow with the **Voicebot** (streaming) applet and paste the URL.
3. Inbound callers get synthetic consent for the call they initiated. The AI disclosure is still spoken first.

## Verification checklist (first live call)

- [ ] **Integrations** shows Exotel as *ready* (credentials present). There is no separate Exotel
      credential test; the first allowlisted call is the test.
- [ ] Dial your own allowlisted handset from Live Call Studio → Phone.
- [ ] Audit shows `CALL_INITIATED`, `CALL_RINGING`, `CALL_CONNECTED`, `AUDIO_STREAM_CONNECTED`.
- [ ] You hear the AI disclosure first; speaking over the AI stops playback (`RESPONSE_CANCELLED`
      with `cancel_ms`).
- [ ] Hanging up produces a terminal status callback and `CALL_DISCONNECTED`.
- [ ] Call History shows measured (not simulated) STT, LLM and TTS latency.
- [ ] If recording was enabled with consent, playback works for a permitted role, and the access is audited.

## Known limitation

AgentStream does not expose a live warm transfer to a human in this integration. "Transfer to human"
queues a **priority callback** by a human executive and tells the customer so.
