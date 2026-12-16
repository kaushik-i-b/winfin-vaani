import { Button } from "@salt-ds/core";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { AppShell, Panel, Stat, StatusPill } from "../components/AppShell";
import { AuditConsole } from "../components/AuditConsole";
import { Transcript } from "../components/Transcript";
import { api, download, errorText, wsUrl } from "../lib/api";
import { dt, dur, FIELD_LABELS, fieldValue, humanize, inr, langName, LANGS, ms } from "../lib/format";
import { useUI } from "../lib/store";
import type { AuditEvent, CallState, CallSummary, Utterance } from "../lib/types";

export type CallRow = {
  id: string; mode: string; simulated: boolean; status: string; disposition: string | null; product_code: string;
  language_initial: string | null; language_final: string | null; customer_name: string | null; phone_masked: string | null;
  scenario_code: string | null; started_at: string; duration_s: number | null; estimated_cost_inr: number | null; eligibility: string | null;
};

export function CallTable({ rows, onOpen }: { rows: CallRow[]; onOpen: (id: string) => void }) {
  return (
    <table className="wv-table" data-testid="call-table">
      <thead><tr><th>Started (IST)</th><th>Customer</th><th>Mode</th><th>Product</th><th>Language</th><th>Duration</th><th>Disposition</th><th>Eligibility</th><th>Est. cost</th></tr></thead>
      <tbody>
        {rows.map((c) => (
          <tr key={c.id} className="click" onClick={() => onOpen(c.id)}>
            <td className="nowrap">{dt(c.started_at)}</td>
            <td>{c.customer_name}<div className="muted mono">{c.phone_masked}</div></td>
            <td>{c.simulated ? <span className="pill warn">simulated{c.scenario_code ? ` · ${c.scenario_code}` : ""}</span> : <span className="pill info">{c.mode}</span>}</td>
            <td>{humanize(c.product_code)}</td>
            <td>{langName(c.language_final ?? c.language_initial)}</td>
            <td className="mono">{dur(c.duration_s)}</td>
            <td><StatusPill value={c.disposition ?? c.status} /></td>
            <td>{c.eligibility ? <StatusPill value={c.eligibility} /> : <span className="muted">—</span>}</td>
            <td className="mono">{inr(c.estimated_cost_inr, 2)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function CallHistory() {
  const nav = useNavigate();
  const [f, setF] = useState({ q: "", mode: "", disposition: "", language: "" });
  const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
  const q = useQuery({ queryKey: ["calls", qs], queryFn: () => api<{ total: number; items: CallRow[] }>(`/api/calls?limit=200&${qs}`), refetchInterval: 10000 });
  return (
    <AppShell title="Call History">
      <Panel title="Calls" sub={`${q.data?.total ?? 0} total`} right={
        <div className="row">
          <input className="wv-input" placeholder="Search name / ID / number" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} aria-label="Search calls" />
          <select className="wv-select" value={f.mode} onChange={(e) => setF({ ...f, mode: e.target.value })} aria-label="Mode"><option value="">All modes</option><option value="simulation">Simulation</option><option value="browser">Browser</option><option value="phone">Phone</option></select>
          <select className="wv-select" value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })} aria-label="Language"><option value="">All languages</option>{Object.keys(LANGS).map((l) => <option key={l} value={l}>{langName(l)}</option>)}</select>
          <select className="wv-select" value={f.disposition} onChange={(e) => setF({ ...f, disposition: e.target.value })} aria-label="Disposition">
            <option value="">All dispositions</option>{["qualified_callback", "callback_scheduled", "human_transfer", "not_interested", "opted_out", "no_response", "operator_ended", "incomplete", "technical_failure"].map((d) => <option key={d} value={d}>{humanize(d)}</option>)}
          </select>
        </div>} bodyClass="">
        {q.data?.items.length ? <CallTable rows={q.data.items} onOpen={(id) => nav(`/calls/${id}`)} /> : <div className="empty">No calls match.</div>}
      </Panel>
    </AppShell>
  );
}

type Detail = {
  call: CallRow & { metrics: { turns?: unknown[]; usage?: { provider: string; metric: string; quantity: number; unit: string; estimated_cost_inr: number | null; is_placeholder: boolean }[]; estimated_cost_inr?: number; pricing_placeholder?: boolean }; eligibility_check: { checks?: { name: string; passed: boolean; detail: string }[] }; provider_call_id: string | null; product_version: number | null; recording_authorised: boolean; telephony_provider: string | null };
  customer: { name: string; phone_masked: string; city: string | null; synthetic: boolean } | null;
  transcript: Utterance[]; events: AuditEvent[]; state: CallState | null; report: Report | null; live: boolean;
};
type Report = {
  summary: string; recommended_next_action: string; simulated: boolean; latency_measured: boolean;
  latency_ms: Record<string, { n: number; p50: number | null; p95: number | null; p99: number | null }>;
  talk_ratio: { customer_words: number; ai_words: number; customer_share: number | null }; interruptions: number;
  language_distribution: Record<string, number>; compliance: { consent_validated: boolean; ai_disclosure_delivered: boolean; policy_blocks: number; pii_redactions: number; provider_errors: number; audit_integrity: { valid: boolean; events: number }; findings: string[] };
  questions_asked?: { type: string; text: string; answered: boolean }[]; unanswered_questions?: { text: string }[]; follow_up_recommendations?: string[]; speech?: { customer_s?: number; ai_s?: number; silence_s?: number }; objections: { type?: string }[];
  callbacks: { scheduled_for: string; kind: string; reason: string }[];
};

export function CallDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const { showTranslation, setShowTranslation } = useUI();
  const [auditOpen, setAuditOpen] = useState(true);
  const q = useQuery({ queryKey: ["call", id], queryFn: () => api<Detail>(`/api/calls/${id}`), refetchInterval: (qq) => (qq.state.data?.live || !qq.state.data?.report ? 3000 : false) });
  const verify = useMutation({ mutationFn: () => api<{ valid: boolean; events: number; sessions: Record<string, { reason: string | null; first_broken_sequence: number | null }> }>(`/api/audit/verify/${id}`) });
  const regen = useMutation({ mutationFn: () => api(`/api/calls/${id}/report`, { method: "POST" }), onSuccess: () => q.refetch() });
  const d = q.data;
  useEffect(() => { if (d?.live) nav(`/studio?call=${id}`); }, [d?.live, id, nav]);
  if (!d) return <AppShell title="Call record"><div className="empty">{q.error ? errorText(q.error) : "Loading…"}</div></AppShell>;
  const r = d.report;
  const st = d.state;
  return (
    <AppShell title="Call record" actions={<><StatusPill value={d.call.simulated ? "simulated" : d.call.mode} /><span className="mono muted">{d.call.id}</span></>}>
      {d.call.simulated && <div className="notice warn" style={{ marginBottom: 10 }}>SIMULATED call (scenario {d.call.scenario_code}). Customer lines scripted; AI responses produced by the real engine. Speech timings are synthetic.</div>}
      <div className="wv-grid k4" style={{ marginBottom: 12 }}>
        <Stat label="Disposition" value={<StatusPill value={d.call.disposition ?? d.call.status} />} sub={dt(d.call.started_at)} />
        <Stat label="Duration" value={dur(d.call.duration_s)} sub={`${langName(d.call.language_initial)} → ${langName(d.call.language_final)}`} />
        <Stat label="Estimated cost" value={inr(d.call.metrics?.estimated_cost_inr, 2)} sub={d.call.metrics?.pricing_placeholder ? "placeholder pricing" : "configured pricing"} />
        <Stat label="Audit chain" testId="audit-chain" value={verify.data ? (verify.data.valid ? "Valid" : "BROKEN") : r ? (r.compliance.audit_integrity.valid ? "Valid" : "BROKEN") : "—"} sub={<a href="#" onClick={(e) => { e.preventDefault(); verify.mutate(); }}>Re-verify now</a>} />
      </div>
      <div className="wv-grid k2" style={{ gridTemplateColumns: "minmax(0,1.3fr) minmax(0,1fr)" }}>
        <Panel title="Transcript" right={<label className="row muted" style={{ gap: 4 }}><input type="checkbox" checked={showTranslation} onChange={(e) => setShowTranslation(e.target.checked)} />English</label>} bodyClass="" fill style={{ height: 720 }}>
          <Transcript items={d.transcript} showTranslation={showTranslation} simulated={d.call.simulated} />
        </Panel>
        <div className="stack">
          <Panel title="Post-call summary" right={
            <div className="row">
              <Button appearance="bordered" onClick={() => download(`/api/calls/${id}/report?format=pdf`, `call-${id}.pdf`)}>PDF</Button>
              <Button appearance="bordered" onClick={() => download(`/api/calls/${id}/report?format=csv`, `call-${id}.csv`)}>CSV</Button>
              <Button appearance="bordered" onClick={() => download(`/api/calls/${id}/report?format=json`, `call-${id}.json`)}>JSON</Button>
              <Button appearance="transparent" onClick={() => regen.mutate()}>Regenerate</Button>
            </div>}>
            {r ? (
              <div className="stack">
                <div data-testid="report-summary">{r.summary}</div>
                <div><b>Next action:</b> {r.recommended_next_action}</div>
                {r.follow_up_recommendations && r.follow_up_recommendations.length > 0 && (
                  <ul className="followups">{r.follow_up_recommendations.map((f) => <li key={f}>{f}</li>)}</ul>
                )}
                <dl className="kv">
                  <dt>Customer</dt><dd>{d.customer?.name} {d.customer?.synthetic ? <span className="pill neutral">synthetic</span> : null}</dd>
                  <dt>Product</dt><dd>{humanize(d.call.product_code)} v{d.call.product_version}</dd>
                  <dt>Talk share</dt><dd>customer {r.talk_ratio.customer_share != null ? Math.round(r.talk_ratio.customer_share * 100) + "%" : "—"} ({r.talk_ratio.customer_words} words) · AI {r.talk_ratio.ai_words} words</dd>
                  {r.speech && <><dt>Speaking time</dt><dd>customer {dur(r.speech.customer_s)} · AI {dur(r.speech.ai_s)} · silence {dur(r.speech.silence_s)}{r.simulated ? " (simulated)" : ""}</dd></>}
                  <dt>Interruptions</dt><dd>{r.interruptions}</dd>
                  <dt>Objections</dt><dd>{r.objections.map((o) => humanize(o.type)).join(", ") || "—"}</dd>
                  {r.questions_asked && <><dt>Questions asked</dt><dd>{r.questions_asked.length ? r.questions_asked.map((q) => `${humanize(q.type)}${q.answered ? "" : " (unanswered)"}`).join(", ") : "—"}</dd></>}
                  {r.unanswered_questions && r.unanswered_questions.length > 0 && <><dt>Unanswered</dt><dd>{r.unanswered_questions.map((q) => `“${q.text}”`).join("; ")}</dd></>}
                  <dt>Callbacks</dt><dd>{r.callbacks.map((c) => `${c.kind.replace("_", " ")} · ${dt(c.scheduled_for)}`).join("; ") || "—"}</dd>
                  <dt>Compliance</dt><dd>consent {r.compliance.consent_validated ? "✓" : "✗"} · AI disclosure {r.compliance.ai_disclosure_delivered ? "✓" : "✗"} · policy blocks {r.compliance.policy_blocks} · PII redactions {r.compliance.pii_redactions} · provider errors {r.compliance.provider_errors}</dd>
                </dl>
              </div>
            ) : <div className="muted">Report is generated automatically after the call ends…</div>}
          </Panel>
          <Panel title="Extracted information">
            {st && Object.keys(st.fields).length ? (
              <table className="wv-table"><tbody>{Object.entries(st.fields).map(([k, f]) => (
                <tr key={k}><td className="muted">{FIELD_LABELS[k] ?? humanize(k)}</td><td><b>{fieldValue(k, f.value)}</b>{f.history?.length ? <div className="muted" style={{ fontSize: 11 }}>was {f.history.map((h) => fieldValue(k, h.value)).join(" → ")}</div> : null}</td><td><span className="pill neutral">{humanize(f.basis)}</span></td></tr>
              ))}</tbody></table>
            ) : <div className="muted">None.</div>}
          </Panel>
          {r && (
            <Panel title="Latency" sub={r.latency_measured ? "measured" : "engine measured · speech simulated"}>
              <table className="wv-table"><thead><tr><th>Stage</th><th>n</th><th>P50</th><th>P95</th><th>P99</th></tr></thead><tbody>
                {Object.entries(r.latency_ms).filter(([, v]) => v.n).map(([k, v]) => <tr key={k}><td>{k.replace(/_ms$/, "").replace(/_/g, " ")}</td><td>{v.n}</td><td>{ms(v.p50)}</td><td>{ms(v.p95)}</td><td>{ms(v.p99)}</td></tr>)}
              </tbody></table>
            </Panel>
          )}
          <Panel title="Pre-call checks">
            <table className="wv-table"><tbody>{d.call.eligibility_check?.checks?.map((c) => <tr key={c.name}><td>{c.passed ? "✓" : "✗"}</td><td>{c.name.replace(/_/g, " ")}</td><td className="muted">{c.detail}</td></tr>)}</tbody></table>
          </Panel>
          {d.call.metrics?.usage && (
            <Panel title="Provider usage" sub="estimates">
              <table className="wv-table"><tbody>{d.call.metrics.usage.map((u, i) => <tr key={i}><td>{u.provider}</td><td>{u.metric.replace(/_/g, " ")}</td><td className="mono">{u.quantity} {u.unit}</td><td className="mono">{inr(u.estimated_cost_inr, 4)}{u.is_placeholder ? " *" : ""}</td></tr>)}</tbody></table>
              {d.call.metrics.pricing_placeholder && <div className="muted" style={{ fontSize: 11 }}>* placeholder price — replace with contracted rates in Cost Analytics.</div>}
            </Panel>
          )}
          {d.call.recording_authorised ? <RecordingPlayer callId={d.call.id} /> : <div className="muted" style={{ fontSize: 11.5 }}>Recording: not authorised for this call (no recording consent or ENABLE_RECORDING=false).</div>}
        </div>
      </div>
      <div style={{ marginTop: 12 }} className="wv-panel">
        <AuditConsole events={d.events} open={auditOpen} onToggle={() => setAuditOpen(!auditOpen)} height={340} />
      </div>
      <div style={{ marginTop: 8 }}><Link to="/calls">← Back to call history</Link></div>
    </AppShell>
  );
}

function RecordingPlayer({ callId }: { callId: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = async () => {
    try {
      const res = await fetch(`/api/calls/${callId}/recording`, { headers: { Authorization: `Bearer ${JSON.parse(localStorage.getItem("winfin-vaani-auth") ?? "{}").state?.token}` } });
      if (!res.ok) throw new Error((await res.json()).detail ?? res.statusText);
      setUrl(URL.createObjectURL(await res.blob()));
    } catch (e) { setErr(errorText(e)); }
  };
  return (
    <Panel title="Recording" sub="authorised">
      {url ? <audio controls src={url} style={{ width: "100%" }} /> : <Button onClick={load}>Load recording</Button>}
      {err && <div className="notice err">{err}</div>}
    </Panel>
  );
}

export function ActiveCalls() {
  const nav = useNavigate();
  const [calls, setCalls] = useState<CallSummary[]>([]);
  const [feed, setFeed] = useState<string[]>([]);
  useEffect(() => {
    const ws = new WebSocket(wsUrl("/ws/live"));
    ws.onmessage = (e) => {
      const m = JSON.parse(e.data);
      if (m.type === "snapshot") setCalls(m.calls);
      if (m.type === "call_started") { setCalls((c) => [m.call, ...c.filter((x) => x.id !== m.call.id)]); setFeed((f) => [`${new Date().toLocaleTimeString()} · started · ${m.call.customer_name} (${m.call.simulated ? "simulated" : m.call.mode})`, ...f].slice(0, 50)); }
      if (m.type === "call_ended") { setCalls((c) => c.filter((x) => x.id !== m.call.id)); setFeed((f) => [`${new Date().toLocaleTimeString()} · ended · ${m.call.customer_name} · ${humanize(m.disposition)}`, ...f].slice(0, 50)); }
      if (m.type === "callback_due") setFeed((f) => [`${new Date().toLocaleTimeString()} · callback due (${humanize(m.kind)})`, ...f].slice(0, 50));
    };
    return () => ws.close();
  }, []);
  const cb = useQuery({ queryKey: ["callbacks"], queryFn: () => api<{ id: string; scheduled_for: string; kind: string; reason: string; status: string; customer: string; phone_masked: string; call_id: string; priority: number }[]>("/api/callbacks"), refetchInterval: 10000 });
  return (
    <AppShell title="Active Calls">
      <div className="wv-grid k2" style={{ gridTemplateColumns: "minmax(0,1.6fr) minmax(0,1fr)" }}>
        <Panel title="Live now" sub={`${calls.length} active`} bodyClass="">
          {calls.length ? (
            <table className="wv-table"><thead><tr><th>Customer</th><th>Mode</th><th>Product</th><th>Language</th><th>Stage</th><th>Status</th></tr></thead><tbody>
              {calls.map((c) => <tr key={c.id} className="click" onClick={() => nav(`/studio?call=${c.id}`)}><td>{c.customer_name}<div className="muted mono">{c.phone_masked}</div></td><td>{c.simulated ? <span className="pill warn">simulated</span> : c.mode}</td><td>{c.product_name}</td><td>{langName(c.language)}</td><td>{humanize(c.stage)}</td><td><StatusPill value={c.status} /></td></tr>)}
            </tbody></table>
          ) : <div className="empty">No active calls. Start one from the Live Call Studio.</div>}
        </Panel>
        <Panel title="Activity feed">{feed.length ? feed.map((f, i) => <div key={i} className="muted" style={{ padding: "3px 0", borderBottom: "1px dashed #eee" }}>{f}</div>) : <div className="muted">Waiting for events…</div>}</Panel>
      </div>
      <Panel title="Callbacks & human transfers" sub="queued by calls or operators; never auto-dialled" style={{ marginTop: 12 }} bodyClass="">
        <table className="wv-table"><thead><tr><th>Scheduled (IST)</th><th>Customer</th><th>Type</th><th>Reason</th><th>Priority</th><th>Status</th><th>Call</th></tr></thead><tbody>
          {cb.data?.map((c) => <tr key={c.id}><td>{dt(c.scheduled_for)}</td><td>{c.customer}<div className="muted mono">{c.phone_masked}</div></td><td>{c.kind === "human_executive" ? <span className="pill info">human executive</span> : "AI callback"}</td><td>{humanize(c.reason)}</td><td>{c.priority}</td><td><StatusPill value={c.status} /></td><td>{c.call_id && <Link to={`/calls/${c.call_id}`}>open</Link>}</td></tr>)}
        </tbody></table>
        {!cb.data?.length && <div className="empty">No callbacks.</div>}
      </Panel>
    </AppShell>
  );
}
