import { Button } from "@salt-ds/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AppShell, Panel, StatusPill } from "../components/AppShell";
import { AuditConsole } from "../components/AuditConsole";
import { IntelPanel } from "../components/IntelPanel";
import { Transcript } from "../components/Transcript";
import { Waveform } from "../components/Waveform";
import { api, errorText, wsUrl } from "../lib/api";
import { startVoiceSession, type VoiceSession } from "../lib/browserAudio";
import { dur, langName, LANGS } from "../lib/format";
import { useAuth, useUI } from "../lib/store";
import { useLiveCall } from "../lib/useLiveCall";

type Scenario = { code: string; title: string; language: string; product: string; customer_name: string; description: string; llm_mode: string };
type Customer = { id: string; name: string; phone_masked: string; language: string; consent_purpose: string | null; suppressed: boolean; allowlisted: boolean };
type Product = { code: string; name: string; lender: string; is_active: boolean };
type Voices = { status: string; voices: { voice_id: string; display_name: string; languages: string[] }[]; defaults: Record<string, string> };
type Providers = { flags: { enable_real_calls: boolean }; providers: { name: string; kind: string; status: string; active: boolean }[]; infrastructure: { public_websocket_url: boolean } };

export default function LiveCallStudio() {
  const [params, setParams] = useSearchParams();
  const callId = params.get("call");
  const live = useLiveCall(callId);
  const { auditOpen, setAuditOpen, showTranslation, setShowTranslation } = useUI();
  const can = useAuth((s) => s.can);
  const qc = useQueryClient();
  const [mode, setMode] = useState<"simulation" | "browser" | "phone">("simulation");
  const [scenario, setScenario] = useState("S01");
  const [customerId, setCustomerId] = useState("");
  const [product, setProduct] = useState("personal_loan");
  const [language, setLanguage] = useState("hi-IN");
  const [voice, setVoice] = useState("");
  const [speed, setSpeed] = useState(1);
  const [confirmReal, setConfirmReal] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [checks, setChecks] = useState<{ name: string; passed: boolean; detail: string }[] | null>(null);
  const [hl, setHl] = useState<string | null>(null);
  const [muted, setMuted] = useState(false);
  const [paused, setPaused] = useState(false);
  const voiceRef = useRef<VoiceSession | null>(null);
  const [micLevels, setMicLevels] = useState<{ customer: number; ai: number }[]>([]);
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 500); return () => clearInterval(t); }, []);

  const scenarios = useQuery({ queryKey: ["scenarios"], queryFn: () => api<Scenario[]>("/api/scenarios") });
  const customers = useQuery({ queryKey: ["customers"], queryFn: () => api<Customer[]>("/api/customers"), enabled: can("customers:read") });
  const products = useQuery({ queryKey: ["products"], queryFn: () => api<Product[]>("/api/products") });
  const voices = useQuery({ queryKey: ["voices"], queryFn: () => api<Voices>("/api/playground/voices") });
  const providers = useQuery({ queryKey: ["providers"], queryFn: () => api<Providers>("/api/providers") });

  const sc = scenarios.data?.find((s) => s.code === scenario);
  const cust = customers.data?.find((c) => c.id === customerId);
  const isLive = !!callId && !live.ended && live.status !== "completed" && live.status !== "failed";
  const simulated = live.call?.simulated ?? mode === "simulation";
  const realReady = (k: string) => providers.data?.providers.find((p) => p.kind === k && p.active)?.status === "ready";
  const browserReady = realReady("stt") && realReady("tts") && realReady("llm");
  const phoneReady = browserReady && realReady("telephony") && providers.data?.flags.enable_real_calls && providers.data?.infrastructure.public_websocket_url;

  const start = useMutation({
    mutationFn: async () => {
      setError(null); setChecks(null);
      const body: Record<string, unknown> = { mode, voice_id: voice || undefined };
      if (mode === "simulation") Object.assign(body, { scenario_code: scenario, speed });
      else Object.assign(body, { customer_id: customerId, product_code: product, language, confirm_real_call: confirmReal });
      return api<{ call: { id: string } }>("/api/calls", { method: "POST", json: body });
    },
    onSuccess: async (r) => {
      setParams({ call: r.call.id });
      qc.invalidateQueries({ queryKey: ["live"] });
      if (mode === "browser") {
        try {
          voiceRef.current = await startVoiceSession({
            url: wsUrl(`/ws/voice/${r.call.id}`),
            onLevel: (mic, ai) => setMicLevels((h) => [...h.slice(-159), { customer: mic, ai }]),
            onClose: () => { voiceRef.current = null; },
          });
        } catch (e) {
          setError(`Microphone/WebSocket error: ${errorText(e)}`);
        }
      }
    },
    onError: (e: unknown) => {
      setError(errorText(e));
      const d = (e as { detail?: { checks?: { name: string; passed: boolean; detail: string }[] } }).detail;
      if (d?.checks) setChecks(d.checks);
    },
  });

  const action = useMutation({
    mutationFn: (a: { action: string; when?: string }) => api(`/api/calls/${callId}/actions/${a.action}`, { method: "POST", json: { when: a.when } }),
    onError: (e) => setError(errorText(e)),
  });

  useEffect(() => () => voiceRef.current?.stop(), []);
  useEffect(() => { if (live.ended) { voiceRef.current?.stop(); voiceRef.current = null; } }, [live.ended]);

  const connectedAt = live.events.find((e) => e.event_type === "CALL_CONNECTED")?.timestamp;
  const elapsed = connectedAt ? ((live.ended ? new Date(live.events[live.events.length - 1]?.timestamp ?? now).getTime() : now) - new Date(connectedAt).getTime()) / 1000 : 0;
  const levels = live.call?.mode === "browser" && micLevels.length ? micLevels : live.levelHistory;
  const consentEv = live.events.find((e) => e.event_type === "CONSENT_VALIDATED" || e.event_type === "CONSENT_REJECTED");
  const sp = live.speaking;
  const listening = isLive && live.status === "connected" && !sp.ai && !sp.customer && !sp.processing;

  const endCall = () => { voiceRef.current?.stop(); action.mutate({ action: "end" }); };
  const tomorrow11 = () => { const d = new Date(); d.setDate(d.getDate() + 1); d.setHours(11, 0, 0, 0); return d.toISOString(); };

  return (
    <AppShell title="Live Call Studio" flush actions={live.call && <StatusPill value={live.call.simulated ? "simulated" : live.call.mode} />}>
      <div className="studio">
        {/* LEFT */}
        <div className="col scroll">
          <Panel title="New conversation">
            <div className="stack">
              <div className="row" role="radiogroup" aria-label="Call mode">
                {(["simulation", "browser", "phone"] as const).map((m) => (
                  <label key={m} className="row" style={{ gap: 4 }}>
                    <input type="radio" name="mode" checked={mode === m} onChange={() => setMode(m)} disabled={isLive} />
                    {m === "simulation" ? "Simulation" : m === "browser" ? "Browser voice" : "Phone (Exotel)"}
                  </label>
                ))}
              </div>
              {mode === "simulation" ? (
                <>
                  <select className="wv-select" value={scenario} onChange={(e) => setScenario(e.target.value)} disabled={isLive} aria-label="Scenario">
                    {scenarios.data?.map((s) => <option key={s.code} value={s.code}>{s.code} · {s.title}</option>)}
                  </select>
                  {sc && <div className="muted" style={{ fontSize: 11.5 }}>{sc.description}</div>}
                  <label className="row">Speed
                    <select className="wv-select" value={speed} onChange={(e) => setSpeed(Number(e.target.value))} disabled={isLive} aria-label="Speed">
                      <option value={1}>Real-time</option><option value={0.5}>2× faster</option><option value={0.25}>4× faster</option><option value={0}>Instant (no pacing)</option>
                    </select>
                  </label>
                </>
              ) : (
                <>
                  <select className="wv-select" value={customerId} onChange={(e) => { setCustomerId(e.target.value); const c = customers.data?.find((x) => x.id === e.target.value); if (c?.language) setLanguage(c.language); }} disabled={isLive} aria-label="Customer">
                    <option value="">Select customer…</option>
                    {customers.data?.filter((c) => mode === "browser" || c.allowlisted).map((c) => (
                      <option key={c.id} value={c.id}>{c.name} · {c.phone_masked}{c.suppressed ? " (DND)" : ""}</option>
                    ))}
                  </select>
                  {mode === "phone" && !customers.data?.some((c) => c.allowlisted) && <div className="notice warn">No allowlisted test numbers. Set ALLOWED_TEST_NUMBERS and restart the API.</div>}
                  <select className="wv-select" value={product} onChange={(e) => setProduct(e.target.value)} disabled={isLive} aria-label="Product">
                    {products.data?.filter((p) => p.is_active).map((p) => <option key={p.code} value={p.code}>{p.name} — {p.lender}</option>)}
                  </select>
                  <select className="wv-select" value={language} onChange={(e) => setLanguage(e.target.value)} disabled={isLive} aria-label="Language">
                    {Object.entries(LANGS).map(([k, v]) => <option key={k} value={k}>{v.name} ({v.native})</option>)}
                  </select>
                  <select className="wv-select" value={voice} onChange={(e) => setVoice(e.target.value)} disabled={isLive} aria-label="AI voice">
                    <option value="">Default voice for language ({voices.data?.defaults[language] ?? "—"})</option>
                    {voices.data?.voices.filter((v) => v.languages.includes(language)).map((v) => <option key={v.voice_id} value={v.voice_id}>{v.display_name}</option>)}
                  </select>
                  {mode === "browser" && !browserReady && <div className="notice warn">Browser voice needs real STT, TTS and LLM providers configured (see Integrations). It never falls back to simulation.</div>}
                  {mode === "phone" && (
                    <>
                      {!phoneReady && <div className="notice warn">Phone mode requires Exotel credentials, public HTTPS/WSS URLs, ENABLE_REAL_CALLS=true and real STT/TTS/LLM.</div>}
                      <label className="row" style={{ gap: 6 }}><input type="checkbox" checked={confirmReal} onChange={(e) => setConfirmReal(e.target.checked)} />I confirm this is a consented, allowlisted test number and a real (paid) call will be placed.</label>
                    </>
                  )}
                </>
              )}
              <Button sentiment="accented" disabled={isLive || start.isPending || (mode !== "simulation" && !customerId) || (mode === "phone" && !confirmReal)} onClick={() => start.mutate()} data-testid="start-call">
                {start.isPending ? "Starting…" : "Start call"}
              </Button>
              {error && <div className="notice err" data-testid="call-error">{error}</div>}
              {checks && (
                <table className="wv-table"><tbody>{checks.map((c) => (
                  <tr key={c.name}><td>{c.passed ? "✓" : "✗"}</td><td>{c.name.replace(/_/g, " ")}</td><td className="muted">{c.detail}</td></tr>
                ))}</tbody></table>
              )}
            </div>
          </Panel>

          <Panel title="Customer & call" right={live.call && <StatusPill value={live.status} />}>
            <dl className="kv">
              <dt>Customer</dt><dd>{live.call?.customer_name ?? cust?.name ?? sc?.customer_name ?? "—"}</dd>
              <dt>Mobile</dt><dd className="mono">{live.call?.phone_masked ?? cust?.phone_masked ?? "—"}</dd>
              <dt>Loan product</dt><dd>{live.state?.product ? `${live.state.product.name} (v${live.state.product.version ?? 1})` : live.call?.product_name ?? "—"}</dd>
              <dt>Lender</dt><dd>{live.state?.product?.lender ?? "—"}</dd>
              <dt>Language</dt><dd>{langName(live.state?.language ?? live.call?.language ?? (mode === "simulation" ? sc?.language : language))}</dd>
              <dt>AI voice</dt><dd>{live.call?.providers?.tts === "simulation" ? "— (simulated, no audio)" : voice || voices.data?.defaults[live.state?.language ?? language] || "—"}</dd>
              <dt>Consent</dt><dd>{consentEv ? <StatusPill value={consentEv.event_type === "CONSENT_VALIDATED" ? "validated" : "rejected"} /> : cust ? (cust.consent_purpose ? cust.consent_purpose.replace(/_/g, " ") : "none") : "—"}</dd>
              <dt>Call mode</dt><dd>{live.call ? (live.call.simulated ? "Simulation" : live.call.mode) : "—"}</dd>
              <dt>Duration</dt><dd className="mono">{connectedAt ? dur(elapsed) : "—"}</dd>
              <dt>Connection</dt><dd>{callId ? (live.connected ? "event stream connected" : "reconnecting…") : "—"}</dd>
              <dt>Providers</dt><dd className="muted" style={{ fontSize: 11 }}>{live.call?.providers ? Object.entries(live.call.providers).filter(([k]) => ["stt", "tts", "llm", "telephony"].includes(k)).map(([k, v]) => `${k}: ${v}`).join(" · ") : "—"}</dd>
            </dl>
          </Panel>

          <Panel title="Call controls" sub={live.call?.simulated ? "simulation" : undefined}>
            <div className="controls">
              <Button sentiment="negative" className="full" disabled={!isLive} onClick={endCall} data-testid="end-call">End call</Button>
              <Button disabled={!isLive || simulated} onClick={() => { setMuted(!muted); action.mutate({ action: muted ? "unmute" : "mute" }); }}>{muted ? "Unmute AI" : "Mute AI"}</Button>
              <Button disabled={!isLive || simulated || paused} onClick={() => { setPaused(true); action.mutate({ action: "pause" }); }}>Pause AI</Button>
              <Button disabled={!isLive || simulated || !paused} onClick={() => { setPaused(false); action.mutate({ action: "resume" }); }}>Resume AI</Button>
              <Button disabled={!isLive} onClick={() => action.mutate({ action: "transfer" })} title="Exotel Connect Voice AI has no live warm transfer; a priority human callback is queued">Transfer to human</Button>
              <Button disabled={!isLive} onClick={() => action.mutate({ action: "callback", when: tomorrow11() })}>Schedule callback</Button>
              <Button disabled={!isLive} onClick={() => action.mutate({ action: "dnc" })}>Mark Do Not Call</Button>
            </div>
            {simulated && isLive && <div className="muted" style={{ fontSize: 11, marginTop: 6 }}>Mute/Pause act on real audio and are disabled in simulation.</div>}
          </Panel>
        </div>

        {/* CENTRE */}
        <div className="col" style={{ minHeight: 0 }}>
          <Panel title="Live audio" right={
            <div className="indicators">
              <span className={`ind cust ${sp.customer ? "on" : ""}`}><i />Customer speaking</span>
              <span className={`ind ai ${sp.ai ? "on" : ""}`}><i />AI speaking</span>
              <span className={`ind listen ${listening ? "on" : ""}`}><i />Listening</span>
              <span className={`ind proc ${sp.processing && !sp.ai ? "on" : ""}`}><i />Processing</span>
            </div>
          } bodyClass="">
            <Waveform history={levels} synthetic={live.level.synthetic || simulated} />
          </Panel>
          <Panel title="Conversation" sub={live.state ? `detected: ${langName(live.state.language)}` : undefined} right={
            <label className="row muted" style={{ gap: 4 }}><input type="checkbox" checked={showTranslation} onChange={(e) => setShowTranslation(e.target.checked)} />English translation</label>
          } bodyClass="" fill>
            <Transcript items={live.transcript} partial={live.partial} metrics={live.metrics} showTranslation={showTranslation} highlightId={hl} simulated={simulated} />
          </Panel>
          {live.ended && (
            <div className="notice" data-testid="call-ended" style={{ flex: "none", maxHeight: 120, overflow: "auto" }}>
              Call ended — {String(live.ended.reason ?? "").replace(/_/g, " ")} · disposition <b>{String(live.ended.disposition ?? "").replace(/_/g, " ")}</b>.
              {live.report ? ` Report: ${live.report}` : " Post-call report generating…"}{" "}
              <a href={`/calls/${callId}`}>Open call record</a>
            </div>
          )}
        </div>

        {/* RIGHT */}
        <div className="col scroll">
          <IntelPanel state={live.state} transcript={live.transcript} onSource={(id) => { setHl(id); setTimeout(() => setHl(null), 2500); }} />
        </div>
      </div>
      <AuditConsole events={live.events} open={auditOpen} onToggle={() => setAuditOpen(!auditOpen)} />
    </AppShell>
  );
}
