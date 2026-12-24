import { Button } from "@salt-ds/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { AppShell, Panel, StatusPill } from "../components/AppShell";
import { api, errorText } from "../lib/api";
import { dt, humanize, langName, LANGS } from "../lib/format";
import { useAuth } from "../lib/store";

type Campaign = { id: string; name: string; product_code: string; mode: string; status: string; concurrency: number; max_retries: number; window: string; created_at: string; stats: Record<string, unknown>; lead_counts: Record<string, number>; running: boolean };
type Product = { code: string; name: string };

export function Campaigns() {
  const qc = useQueryClient();
  const can = useAuth((s) => s.can);
  const list = useQuery({ queryKey: ["campaigns"], queryFn: () => api<Campaign[]>("/api/campaigns"), refetchInterval: 4000 });
  const products = useQuery({ queryKey: ["products"], queryFn: () => api<Product[]>("/api/products") });
  const [form, setForm] = useState({ name: "Diwali personal-loan outreach (demo)", product_code: "personal_loan", mode: "simulation", concurrency: 2, max_retries: 1, window_start: "10:00", window_end: "19:00" });
  const [msg, setMsg] = useState<string | null>(null);
  const [importRes, setImportRes] = useState<Record<string, unknown> | null>(null);
  const create = useMutation({ mutationFn: () => api("/api/campaigns", { method: "POST", json: form }), onSuccess: () => qc.invalidateQueries({ queryKey: ["campaigns"] }), onError: (e) => setMsg(errorText(e)) });
  const act = useMutation({ mutationFn: (a: { id: string; action: string }) => api(`/api/campaigns/${a.id}/${a.action}`, { method: "POST" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["campaigns"] }), onError: (e) => setMsg(errorText(e)) });
  const upload = async (id: string, file: File) => {
    const fd = new FormData(); fd.append("file", file);
    try { setImportRes(await api(`/api/campaigns/${id}/import`, { method: "POST", body: fd })); qc.invalidateQueries({ queryKey: ["campaigns"] }); } catch (e) { setMsg(errorText(e)); }
  };
  const sample = "name,phone,language,city,consent_purpose,consent_evidence\nDemo Lead One,+919000000301,hi-IN,Indore,loan_marketing,WEBFORM-2026-11-0001\nDemo Lead Two,+919000000302,kn-IN,Hubballi,loan_marketing,WEBFORM-2026-11-0002\nDemo Lead Two (dup),+919000000302,kn-IN,Hubballi,loan_marketing,WEBFORM-2026-11-0002\nNo Consent Lead,+919000000303,mr-IN,Nagpur,,\nBad Number,12345,gu-IN,Rajkot,loan_marketing,WEBFORM-X\n";
  return (
    <AppShell title="Campaigns">
      <div className="notice" style={{ marginBottom: 12 }}>Simulation campaigns replay demo conversations per lead. <b>Bulk real calling is disabled by default</b> and requires ENABLE_REAL_CALLS and ENABLE_BULK_CALLS plus allowlisted, consented numbers. Every lead passes consent, suppression, calling-window and frequency checks before dialling.</div>
      {msg && <div className="notice err" style={{ marginBottom: 12 }} onClick={() => setMsg(null)}>{msg}</div>}
      <div className="wv-grid k2" style={{ gridTemplateColumns: "minmax(0,1fr) minmax(0,2fr)" }}>
        <Panel title="New campaign">
          <div className="stack">
            <input className="wv-input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} aria-label="Campaign name" />
            <select className="wv-select" value={form.product_code} onChange={(e) => setForm({ ...form, product_code: e.target.value })} aria-label="Product">{products.data?.map((p) => <option key={p.code} value={p.code}>{p.name}</option>)}</select>
            <select className="wv-select" value={form.mode} onChange={(e) => setForm({ ...form, mode: e.target.value })} aria-label="Mode"><option value="simulation">Simulation</option><option value="phone">Phone (requires bulk calling enabled)</option></select>
            <div className="row"><label>Concurrency <input className="wv-input" type="number" min={1} max={10} value={form.concurrency} onChange={(e) => setForm({ ...form, concurrency: Number(e.target.value) })} style={{ width: 60 }} /></label>
              <label>Retries <input className="wv-input" type="number" min={0} max={3} value={form.max_retries} onChange={(e) => setForm({ ...form, max_retries: Number(e.target.value) })} style={{ width: 60 }} /></label></div>
            <div className="row"><label>Window <input className="wv-input" value={form.window_start} onChange={(e) => setForm({ ...form, window_start: e.target.value })} style={{ width: 70 }} /></label>–<input className="wv-input" value={form.window_end} onChange={(e) => setForm({ ...form, window_end: e.target.value })} style={{ width: 70 }} /> IST</div>
            <Button sentiment="accented" disabled={!can("campaigns:manage")} onClick={() => create.mutate()}>Create campaign</Button>
            <a href={`data:text/csv;charset=utf-8,${encodeURIComponent(sample)}`} download="sample-leads.csv">Download sample CSV (synthetic)</a>
          </div>
        </Panel>
        <Panel title="Campaigns" bodyClass="">
          <table className="wv-table"><thead><tr><th>Name</th><th>Mode</th><th>Product</th><th>Leads</th><th>Status</th><th>Actions</th></tr></thead><tbody>
            {list.data?.map((c) => (
              <tr key={c.id}>
                <td>{c.name}<div className="muted">{dt(c.created_at)} · window {c.window} · concurrency {c.concurrency}</div></td>
                <td>{c.mode === "simulation" ? <span className="pill warn">simulation</span> : <span className="pill info">phone</span>}</td>
                <td>{humanize(c.product_code)}</td>
                <td className="mono">{Object.entries(c.lead_counts).map(([k, v]) => `${k}: ${v}`).join(" · ") || "—"}</td>
                <td><StatusPill value={c.status} /></td>
                <td className="row">
                  <label className="saltButton" style={{ cursor: "pointer", color: "var(--wv-blue)" }}>Import CSV<input type="file" accept=".csv" hidden onChange={(e) => e.target.files?.[0] && upload(c.id, e.target.files[0])} /></label>
                  <Button appearance="bordered" disabled={c.running} onClick={() => act.mutate({ id: c.id, action: "start" })}>Start</Button>
                  <Button appearance="transparent" disabled={!c.running} onClick={() => act.mutate({ id: c.id, action: "pause" })}>Pause</Button>
                  <Button appearance="transparent" onClick={() => act.mutate({ id: c.id, action: "terminate" })}>Terminate</Button>
                </td>
              </tr>
            ))}
          </tbody></table>
          {!list.data?.length && <div className="empty">No campaigns yet.</div>}
          {importRes && (
            <div style={{ padding: 10 }}>
              <div className="section-title">Import result</div>
              <div className="mono">total {String(importRes.total)} · imported {String(importRes.imported)} · duplicates {String(importRes.duplicates)} · invalid {String(importRes.invalid)} · no consent {String(importRes.no_consent)} · suppressed {String(importRes.suppressed)}</div>
              <table className="wv-table"><tbody>{(importRes.rows as { line: number; status: string; errors?: string[]; phone: string }[]).map((r) => <tr key={r.line}><td>line {r.line}</td><td className="mono">{r.phone}</td><td><StatusPill value={r.status} /></td><td className="muted">{r.errors?.join(", ")}</td></tr>)}</tbody></table>
            </div>
          )}
        </Panel>
      </div>
    </AppShell>
  );
}

export function Leads() {
  const q = useQuery({ queryKey: ["leads"], queryFn: () => api<{ id: string; status: string; product_code: string; source: string; customer: string; phone_masked: string; language: string; updated_at: string }[]>("/api/leads") });
  return (
    <AppShell title="Leads">
      <Panel title="Leads" sub={`${q.data?.length ?? 0}`} bodyClass="">
        <table className="wv-table"><thead><tr><th>Customer</th><th>Language</th><th>Product</th><th>Source</th><th>Status</th><th>Updated</th></tr></thead><tbody>
          {q.data?.map((l) => <tr key={l.id}><td>{l.customer}<div className="muted mono">{l.phone_masked}</div></td><td>{langName(l.language)}</td><td>{humanize(l.product_code)}</td><td>{humanize(l.source)}</td><td><StatusPill value={l.status} /></td><td>{dt(l.updated_at)}</td></tr>)}
        </tbody></table>
      </Panel>
    </AppShell>
  );
}

type Customer = { id: string; name: string; phone_masked: string; phone: string | null; language: string; city: string | null; segment: string | null; synthetic: boolean; suppressed: boolean; consent_purpose: string | null; allowlisted: boolean; created_at: string };

export function Customers() {
  const qc = useQueryClient();
  const can = useAuth((s) => s.can);
  const [q, setQ] = useState("");
  const list = useQuery({ queryKey: ["customers", q], queryFn: () => api<Customer[]>(`/api/customers?q=${encodeURIComponent(q)}`) });
  const [f, setF] = useState({ name: "", phone: "", language: "hi-IN", city: "", consent_purpose: "loan_marketing", consent_evidence: "", recording_consent: false });
  const [msg, setMsg] = useState<string | null>(null);
  const add = useMutation({ mutationFn: () => api("/api/customers", { method: "POST", json: f }), onSuccess: () => { setMsg("Customer added."); qc.invalidateQueries({ queryKey: ["customers"] }); }, onError: (e) => setMsg(errorText(e)) });
  return (
    <AppShell title="Customers">
      <div className="wv-grid k2" style={{ gridTemplateColumns: "minmax(0,2.2fr) minmax(0,1fr)" }}>
        <Panel title="Customers" sub="phone numbers encrypted at rest; masked in UI" right={<input className="wv-input" placeholder="Search name" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search customers" />} bodyClass="">
          <table className="wv-table"><thead><tr><th>Name</th><th>Mobile</th><th>Language</th><th>City</th><th>Consent</th><th>Flags</th></tr></thead><tbody>
            {list.data?.map((c) => <tr key={c.id}><td>{c.name}</td><td className="mono">{c.phone ?? c.phone_masked}</td><td>{langName(c.language)}</td><td>{c.city ?? "—"}</td><td>{c.consent_purpose ? <span className="pill ok">{humanize(c.consent_purpose)}</span> : <span className="pill err">none</span>}</td>
              <td className="row">{c.synthetic && <span className="pill neutral">synthetic</span>}{c.suppressed && <span className="pill err">DND</span>}{c.allowlisted && <span className="pill info">allowlisted</span>}</td></tr>)}
          </tbody></table>
        </Panel>
        <Panel title="Add customer with consent">
          <div className="stack">
            <input className="wv-input" placeholder="Full name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} aria-label="Name" />
            <input className="wv-input" placeholder="+91 mobile number" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} aria-label="Phone" />
            <select className="wv-select" value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })} aria-label="Language">{Object.keys(LANGS).map((l) => <option key={l} value={l}>{langName(l)}</option>)}</select>
            <input className="wv-input" placeholder="City" value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })} aria-label="City" />
            <select className="wv-select" value={f.consent_purpose} onChange={(e) => setF({ ...f, consent_purpose: e.target.value })} aria-label="Consent purpose"><option value="loan_marketing">Loan marketing</option><option value="loan_servicing">Loan servicing</option><option value="callback_requested">Callback requested</option></select>
            <input className="wv-input" placeholder="Consent evidence reference (form ID, recording ref)" value={f.consent_evidence} onChange={(e) => setF({ ...f, consent_evidence: e.target.value })} aria-label="Consent evidence" />
            <label className="row"><input type="checkbox" checked={f.recording_consent} onChange={(e) => setF({ ...f, recording_consent: e.target.checked })} />Recording consent captured</label>
            <Button sentiment="accented" disabled={!can("compliance:manage") || !f.name || !f.phone} onClick={() => add.mutate()}>Add customer</Button>
            {msg && <div className="notice">{msg}</div>}
            <div className="muted" style={{ fontSize: 11.5 }}>Real calls additionally require the number in ALLOWED_TEST_NUMBERS during the initial demonstration.</div>
          </div>
        </Panel>
      </div>
    </AppShell>
  );
}
