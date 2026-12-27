import { Button } from "@salt-ds/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { AppShell, Panel, Stat, StatusPill } from "../components/AppShell";
import { AuditConsole, CATEGORY_COLORS } from "../components/AuditConsole";
import { Chart } from "../components/Chart";
import { api, download, errorText } from "../lib/api";
import { dt, humanize, inr, utcMs } from "../lib/format";
import { useAuth } from "../lib/store";
import type { AuditEvent } from "../lib/types";
import { CallTable, type CallRow } from "./Calls";

export function Compliance() {
  const qc = useQueryClient();
  const can = useAuth((s) => s.can);
  const ov = useQuery({ queryKey: ["compliance"], queryFn: () => api<Record<string, string | number | boolean>>("/api/compliance/overview") });
  const consents = useQuery({ queryKey: ["consents"], queryFn: () => api<{ id: string; customer: string; phone_masked: string; purpose: string; channel: string; evidence_ref: string; recording_consent: boolean; captured_at: string; revoked_at: string | null }[]>("/api/compliance/consents") });
  const sup = useQuery({ queryKey: ["suppression"], queryFn: () => api<{ id: string; phone_masked: string; reason: string; source: string; created_at: string; call_id: string | null }[]>("/api/compliance/suppression") });
  const [phone, setPhone] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const add = useMutation({ mutationFn: () => api("/api/compliance/suppression", { method: "POST", json: { phone, reason: "manual_dnd" } }), onSuccess: () => { setPhone(""); qc.invalidateQueries({ queryKey: ["suppression"] }); }, onError: (e) => setMsg(errorText(e)) });
  const del = useMutation({ mutationFn: (id: string) => api(`/api/compliance/suppression/${id}`, { method: "DELETE" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["suppression"] }) });
  const revoke = useMutation({ mutationFn: (id: string) => api(`/api/compliance/consents/${id}/revoke`, { method: "POST" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["consents"] }) });
  const o = ov.data ?? {};
  return (
    <AppShell title="Compliance Centre">
      <div className="notice" style={{ marginBottom: 12 }}>{String(o.statement ?? "")}</div>
      <div className="wv-grid k4" style={{ marginBottom: 12 }}>
        <Stat label="Real calls" value={o.real_calls_enabled ? "Enabled" : "Disabled"} sub={`bulk ${o.bulk_calls_enabled ? "enabled" : "disabled"} · ${o.allowlist_count} allowlisted`} />
        <Stat label="Calling window" value={String(o.calling_window ?? "—")} sub="enforced before dialling" />
        <Stat label="Active consents" value={String(o.consents_active ?? "—")} sub={`${o.suppressed_numbers ?? 0} suppressed numbers`} />
        <Stat label="Blocked before dialling" value={String(o.calls_blocked_precheck ?? 0)} sub={`${o.opt_outs ?? 0} opt-outs honoured`} />
        <Stat label="AI disclosures" value={String(o.disclosures ?? 0)} sub="delivered & audited" />
        <Stat label="Policy blocks" value={String(o.policy_blocks ?? 0)} sub="AI sentences stopped before speech" />
        <Stat label="PII redactions" value={String(o.pii_redactions ?? 0)} sub="OTP/PIN/CVV/card/Aadhaar/PAN" />
        <Stat label="Recording" value={o.recording_enabled ? "Enabled" : "Disabled"} sub="only with recording consent" />
      </div>
      <div className="wv-grid k2">
        <Panel title="Consent records" bodyClass="" style={{ maxHeight: 460, overflow: "auto" }}>
          <table className="wv-table"><thead><tr><th>Customer</th><th>Purpose</th><th>Evidence</th><th>Captured</th><th>Status</th><th /></tr></thead><tbody>
            {consents.data?.map((c) => <tr key={c.id}><td>{c.customer}<div className="muted mono">{c.phone_masked}</div></td><td>{humanize(c.purpose)}<div className="muted">{humanize(c.channel)}{c.recording_consent ? " · recording" : ""}</div></td><td className="mono">{c.evidence_ref}</td><td>{dt(c.captured_at)}</td><td>{c.revoked_at ? <span className="pill err">revoked</span> : <span className="pill ok">active</span>}</td><td>{!c.revoked_at && can("compliance:manage") && <Button appearance="transparent" onClick={() => revoke.mutate(c.id)}>Revoke</Button>}</td></tr>)}
          </tbody></table>
        </Panel>
        <Panel title="Suppression / Do-Not-Call list" right={can("compliance:manage") && <div className="row"><input className="wv-input" placeholder="+91…" value={phone} onChange={(e) => setPhone(e.target.value)} aria-label="Number to suppress" /><Button onClick={() => add.mutate()}>Add</Button></div>} bodyClass="" style={{ maxHeight: 460, overflow: "auto" }}>
          {msg && <div className="notice err">{msg}</div>}
          <table className="wv-table"><thead><tr><th>Number</th><th>Reason</th><th>Source</th><th>Added</th><th /></tr></thead><tbody>
            {sup.data?.map((s) => <tr key={s.id}><td className="mono">{s.phone_masked}</td><td>{humanize(s.reason)}</td><td>{s.source}</td><td>{dt(s.created_at)}</td><td>{can("compliance:manage") && <Button appearance="transparent" onClick={() => del.mutate(s.id)}>Remove</Button>}</td></tr>)}
          </tbody></table>
        </Panel>
      </div>
    </AppShell>
  );
}

export function AuditExplorer() {
  const can = useAuth((s) => s.can);
  const [f, setF] = useState({ q: "", call_id: "", category: "", status: "", simulated: "" });
  const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
  const q = useQuery({ queryKey: ["audit", qs], queryFn: () => api<{ total: number; items: AuditEvent[]; categories: string[] }>(`/api/audit/events?limit=1000&${qs}`) });
  const verify = useMutation({ mutationFn: (id: string) => api<{ valid: boolean; events: number; sessions: Record<string, { valid: boolean; reason: string | null; first_broken_sequence: number | null }> }>(`/api/audit/verify/${id}`) });
  const items = f.call_id ? q.data?.items ?? [] : [...(q.data?.items ?? [])].reverse();
  return (
    <AppShell title="Audit Explorer">
      <Panel title="Search" right={
        <div className="row">
          <input className="wv-input" placeholder="Text search" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} aria-label="Text search" />
          <input className="wv-input" placeholder="Call ID" value={f.call_id} onChange={(e) => setF({ ...f, call_id: e.target.value.trim() })} style={{ width: 280 }} aria-label="Call ID" />
          <select className="wv-select" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} aria-label="Category"><option value="">All categories</option>{q.data?.categories.map((c) => <option key={c}>{c}</option>)}</select>
          <select className="wv-select" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })} aria-label="Status"><option value="">Any status</option><option>ok</option><option>blocked</option><option>error</option><option>degraded</option></select>
          <select className="wv-select" value={f.simulated} onChange={(e) => setF({ ...f, simulated: e.target.value })} aria-label="Simulated"><option value="">Real + simulated</option><option value="false">Real only</option><option value="true">Simulated only</option></select>
        </div>}>
        <div className="row">
          <span className="muted">{q.data?.total ?? 0} matching events (showing up to 1000)</span>
          {f.call_id && <Button appearance="bordered" onClick={() => verify.mutate(f.call_id)}>Verify hash chain</Button>}
          {can("audit:export") && <Button appearance="bordered" onClick={() => download(`/api/audit/export?format=json${f.call_id ? `&call_id=${f.call_id}` : ""}`, "audit.json")}>Export JSON</Button>}
          {can("audit:export") && <Button appearance="bordered" onClick={() => download(`/api/audit/export?format=csv${f.call_id ? `&call_id=${f.call_id}` : ""}`, "audit.csv")}>Export CSV</Button>}
          {verify.data && <span className={`pill ${verify.data.valid ? "ok" : "err"}`} data-testid="chain-result">{verify.data.valid ? `Chain valid · ${verify.data.events} events` : `Chain BROKEN: ${Object.values(verify.data.sessions).map((s) => `${s.reason} at #${s.first_broken_sequence}`).join("; ")}`}</span>}
        </div>
      </Panel>
      <div className="wv-panel" style={{ marginTop: 12 }}>
        <AuditConsole events={items} open onToggle={() => undefined} height={560} />
      </div>
      <div className="muted" style={{ marginTop: 6, fontSize: 11.5 }}>Events are append-only (database trigger) and SHA-256 hash-chained per call session. Legend: {Object.entries(CATEGORY_COLORS).map(([k, c]) => <span key={k} style={{ marginRight: 8 }}><span className="cat" style={{ background: c }} />{k}</span>)} · times in UTC ({utcMs(new Date().toISOString())} now)</div>
    </AppShell>
  );
}

type Costs = {
  breakdown: Record<string, { total_inr: number; by_provider: Record<string, number>; by_kind: Record<string, number>; calls: number; minutes: number; per_call_inr: number | null; per_minute_inr: number | null; per_qualified_lead_inr: number | null }>;
  pricing: { id: string; provider: string; kind: string; metric: string; unit: string; unit_size: number; price: number; version: string; is_placeholder: boolean; source_note: string; effective_to: string | null }[];
  note: string;
};

export function CostAnalytics() {
  const can = useAuth((s) => s.can);
  const qc = useQueryClient();
  const [view, setView] = useState<"real" | "simulated">("simulated");
  const q = useQuery({ queryKey: ["costs"], queryFn: () => api<Costs>("/api/analytics/costs") });
  const b = q.data?.breakdown[view];
  const [sh, setSh] = useState({ monthly_minutes: 100000, gpu_hourly_inr: 250, gpus: 2, concurrency_per_gpu: 20, engineering_monthly_inr: 600000, utilisation: 0.35, managed_cost_per_min_inr: 4 });
  const calc = useMutation({ mutationFn: () => api<Record<string, number | boolean | string>>("/api/analytics/self-hosting", { method: "POST", json: sh }) });
  const [edit, setEdit] = useState<{ provider: string; kind: string; metric: string; unit: string; unit_size: number; price: number; version: string } | null>(null);
  const savePrice = useMutation({ mutationFn: () => api("/api/analytics/pricing", { method: "POST", json: { ...edit, source_note: "contracted rate" } }), onSuccess: () => { setEdit(null); qc.invalidateQueries({ queryKey: ["costs"] }); } });
  return (
    <AppShell title="Cost Analytics" actions={<select className="wv-select" value={view} onChange={(e) => setView(e.target.value as "real" | "simulated")} aria-label="Data set"><option value="real">Real calls</option><option value="simulated">Simulated calls (projected)</option></select>}>
      <div className="notice warn" style={{ marginBottom: 12 }}>{q.data?.note}</div>
      <div className="wv-grid k4" style={{ marginBottom: 12 }}>
        <Stat label="Estimated total" value={inr(b?.total_inr, 2)} sub={`${b?.calls ?? 0} connected calls · ${b?.minutes ?? 0} min`} />
        <Stat label="Per call" value={inr(b?.per_call_inr, 2)} />
        <Stat label="Per minute" value={inr(b?.per_minute_inr, 2)} />
        <Stat label="Per qualified lead" value={inr(b?.per_qualified_lead_inr, 2)} />
      </div>
      <div className="wv-grid k3">
        <Panel title="By provider"><Chart option={{ tooltip: {}, xAxis: { type: "category", data: Object.keys(b?.by_provider ?? {}) }, yAxis: { type: "value", name: "₹" }, series: [{ type: "bar", data: Object.values(b?.by_provider ?? {}) }] }} /></Panel>
        <Panel title="By component"><Chart option={{ tooltip: {}, xAxis: { type: "category", data: Object.keys(b?.by_kind ?? {}) }, yAxis: { type: "value", name: "₹" }, series: [{ type: "bar", data: Object.values(b?.by_kind ?? {}), itemStyle: { color: "#127a6a" } }] }} /></Panel>
        <Panel title="Self-hosting comparison" sub="your assumptions">
          <div className="stack">
            {Object.entries(sh).map(([k, v]) => <label key={k} className="row" style={{ justifyContent: "space-between" }}>{humanize(k)}<input className="wv-input" type="number" value={v} onChange={(e) => setSh({ ...sh, [k]: Number(e.target.value) })} style={{ width: 110 }} /></label>)}
            <Button onClick={() => calc.mutate()}>Calculate</Button>
            {calc.data && <dl className="kv"><dt>Self-hosted / mo</dt><dd>{inr(calc.data.self_hosted_monthly_inr as number)}</dd><dt>Per minute</dt><dd>{inr(calc.data.self_hosted_per_minute_inr as number, 2)}</dd><dt>Managed / mo</dt><dd>{inr(calc.data.managed_monthly_inr as number)}</dd><dt>Break-even</dt><dd>{(calc.data.breakeven_minutes as number)?.toLocaleString("en-IN")} min/mo</dd><dt>Capacity OK</dt><dd>{String(calc.data.capacity_sufficient)}</dd></dl>}
          </div>
        </Panel>
      </div>
      <Panel title="Pricing (versioned)" sub="new prices close the previous version" style={{ marginTop: 12 }} bodyClass="">
        <table className="wv-table"><thead><tr><th>Provider</th><th>Metric</th><th>Price</th><th>Version</th><th>Source</th><th /></tr></thead><tbody>
          {q.data?.pricing.filter((p) => !p.effective_to).map((p) => <tr key={p.id}><td>{p.provider} <span className="muted">({p.kind})</span></td><td>{humanize(p.metric)}</td><td className="mono">₹{p.price} / {p.unit}</td><td className="mono">{p.version}</td><td>{p.is_placeholder ? <span className="pill warn">placeholder</span> : p.source_note}</td><td>{can("admin:manage") && <Button appearance="transparent" onClick={() => setEdit({ provider: p.provider, kind: p.kind, metric: p.metric, unit: p.unit, unit_size: p.unit_size, price: p.price, version: `contract-${new Date().toISOString().slice(0, 10)}` })}>Update</Button>}</td></tr>)}
        </tbody></table>
        {edit && <div className="row" style={{ padding: 10 }}>{edit.provider} · {edit.metric}: ₹<input className="wv-input" type="number" value={edit.price} onChange={(e) => setEdit({ ...edit, price: Number(e.target.value) })} style={{ width: 100 }} /> per {edit.unit} · version <input className="wv-input" value={edit.version} onChange={(e) => setEdit({ ...edit, version: e.target.value })} /><Button sentiment="accented" onClick={() => savePrice.mutate()}>Save</Button><Button appearance="transparent" onClick={() => setEdit(null)}>Cancel</Button></div>}
      </Panel>
    </AppShell>
  );
}

export function Reports() {
  const nav = useNavigate();
  const q = useQuery({ queryKey: ["calls", "reports"], queryFn: () => api<{ items: CallRow[] }>("/api/calls?limit=100") });
  return (
    <AppShell title="Reports">
      <Panel title="Post-call reports" sub="PDF · CSV · JSON per call; open a call for details" bodyClass="">
        <table className="wv-table"><thead><tr><th>Started</th><th>Customer</th><th>Mode</th><th>Disposition</th><th>Download</th></tr></thead><tbody>
          {q.data?.items.filter((c) => c.status !== "rejected").map((c) => <tr key={c.id}><td className="click" onClick={() => nav(`/calls/${c.id}`)}>{dt(c.started_at)}</td><td>{c.customer_name}</td><td>{c.simulated ? <span className="pill warn">simulated</span> : c.mode}</td><td><StatusPill value={c.disposition ?? c.status} /></td>
            <td className="row">{(["pdf", "csv", "json"] as const).map((f) => <Button key={f} appearance="transparent" onClick={() => download(`/api/calls/${c.id}/report?format=${f}`, `call-${c.id}.${f}`)}>{f.toUpperCase()}</Button>)}</td></tr>)}
        </tbody></table>
      </Panel>
      <Panel title="Recent calls" style={{ marginTop: 12 }} bodyClass=""><CallTable rows={(q.data?.items ?? []).slice(0, 10)} onOpen={(id) => nav(`/calls/${id}`)} /></Panel>
    </AppShell>
  );
}
