import { Button } from "@salt-ds/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { AppShell, Panel, StatusPill } from "../components/AppShell";
import { Chart } from "../components/Chart";
import { api, errorText } from "../lib/api";
import { humanize, inr, langName, LANGS } from "../lib/format";
import { useAuth } from "../lib/store";
import { pie, useOverview } from "./Overview";

type Product = { id: string; code: string; name: string; kind: string; lender: string; is_active: boolean; current_version: number; config: Record<string, unknown> & { faqs?: { q: string; a: string }[]; documents?: string[]; disclosures?: string[] }; versions: { version: number; created_at: string; approved_by: string | null }[] };

export function Products() {
  const qc = useQueryClient();
  const can = useAuth((s) => s.can);
  const q = useQuery({ queryKey: ["products"], queryFn: () => api<Product[]>("/api/products") });
  const [sel, setSel] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const p = q.data?.find((x) => x.code === sel) ?? q.data?.[0];
  const save = useMutation({
    mutationFn: () => api(`/api/products/${p!.code}`, { method: "PUT", json: { config: JSON.parse(draft) } }),
    onSuccess: () => { setMsg("Saved as a new version."); qc.invalidateQueries({ queryKey: ["products"] }); },
    onError: (e) => setMsg(errorText(e)),
  });
  return (
    <AppShell title="Loan Products">
      <div className="notice warn" style={{ marginBottom: 12 }}>All lenders and products are <b>fictional demo configurations</b>. The AI quotes only rates inside the approved band of the active product version and never fabricates offers.</div>
      <div className="wv-grid k2" style={{ gridTemplateColumns: "minmax(0,1.3fr) minmax(0,1fr)" }}>
        <Panel title="Products" bodyClass="">
          <table className="wv-table"><thead><tr><th>Product</th><th>Lender</th><th>Amount</th><th>Rate band</th><th>Tenure</th><th>Ver.</th><th>Status</th></tr></thead><tbody>
            {q.data?.map((x) => {
              const c = x.config as Record<string, number>;
              return <tr key={x.code} className={`click ${p?.code === x.code ? "sel" : ""}`} onClick={() => { setSel(x.code); setDraft(JSON.stringify(x.config, null, 2)); setMsg(null); }}>
                <td><b>{x.name}</b><div className="muted">{x.code}</div></td><td>{x.lender}</td><td className="mono">{inr(c.min_amount)}–{inr(c.max_amount)}</td><td className="mono">{c.min_rate}–{c.max_rate}% <span className="muted">(ind. {c.indicative_rate}%)</span></td><td className="mono">{c.min_tenure_months}–{c.max_tenure_months} mo</td><td>v{x.current_version}</td><td><StatusPill value={x.is_active ? "active" : "inactive"} /></td></tr>;
            })}
          </tbody></table>
        </Panel>
        {p && (
          <Panel title={`${p.name} — configuration`} sub={`v${p.current_version}; edits create a new version`}>
            <div className="stack">
              <textarea className="wv-input mono" rows={22} value={draft || JSON.stringify(p.config, null, 2)} onChange={(e) => setDraft(e.target.value)} aria-label="Product configuration JSON" />
              <div className="row"><Button sentiment="accented" disabled={!can("products:manage")} onClick={() => { if (!draft) setDraft(JSON.stringify(p.config, null, 2)); save.mutate(); }}>Save new version</Button><span className="muted">Validation: rate/amount bands, indicative rate within band.</span></div>
              {msg && <div className="notice">{msg}</div>}
              <div className="section-title">Version history</div>
              {p.versions.map((v) => <div key={v.version} className="muted">v{v.version} · {new Date(v.created_at).toLocaleString("en-IN")} · {v.approved_by}</div>)}
            </div>
          </Panel>
        )}
      </div>
    </AppShell>
  );
}

type Agent = { id: string; name: string; persona: string; default_language: string; llm_provider: string; llm_model: string | null; stt_provider: string; tts_provider: string; config: Record<string, unknown> };

export function AgentConfig() {
  const can = useAuth((s) => s.can);
  const agents = useQuery({ queryKey: ["agents"], queryFn: () => api<Agent[]>("/api/agents") });
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api<Record<string, unknown>>("/api/settings"), enabled: can("admin:manage") });
  const prov = useQuery({ queryKey: ["providers"], queryFn: () => api<{ active: Record<string, string>; models: Record<string, string> }>("/api/providers") });
  const [msg, setMsg] = useState<string | null>(null);
  const put = useMutation({ mutationFn: (a: { key: string; value: unknown }) => api(`/api/settings/${a.key}`, { method: "PUT", json: { value: a.value } }), onSuccess: () => { setMsg("Saved."); settings.refetch(); }, onError: (e) => setMsg(errorText(e)) });
  const a = agents.data?.[0];
  const fields: { key: string; label: string; def: unknown }[] = [
    { key: "end_of_turn_silence_ms", label: "End-of-turn silence (ms)", def: 300 },
    { key: "barge_in_min_speech_ms", label: "Barge-in minimum speech (ms)", def: 120 },
    { key: "silence_timeout_s", label: "Silence re-prompt timeout (s)", def: 9 },
    { key: "tts_pace", label: "TTS pace", def: 1.0 },
  ];
  return (
    <AppShell title="AI Agent Configuration">
      <div className="wv-grid k2">
        <Panel title={`Agent: ${a?.name ?? "Vaani"}`} sub="persona & guardrails">
          <div className="stack">
            <div>{a?.persona}</div>
            <dl className="kv">
              <dt>Default language</dt><dd>{langName(a?.default_language)}</dd>
              <dt>STT</dt><dd>{prov.data?.active.stt} · {prov.data?.models.sarvam_stt}</dd>
              <dt>TTS</dt><dd>{prov.data?.active.tts} · {prov.data?.models.sarvam_tts}</dd>
              <dt>LLM</dt><dd>{prov.data?.active.llm} · {prov.data?.active.llm === "openai" ? prov.data?.models.openai : prov.data?.active.llm === "gemini" ? prov.data?.models.gemini : "deterministic templates"}</dd>
              <dt>VAD</dt><dd>{prov.data?.active.vad}</dd>
            </dl>
            <div className="section-title">Non-negotiable rules (code-enforced)</div>
            <ul style={{ margin: 0, paddingLeft: 18, lineHeight: 1.6 }}>
              <li>Discloses AI identity in the first utterance (non-interruptible); never claims to be a bank employee.</li>
              <li>All arithmetic via backend tools; rates only within the approved product band.</li>
              <li>No approval, guarantee or discount claims; per-sentence policy gate before speech.</li>
              <li>Never asks for OTP, UPI PIN, CVV, passwords, ATM PIN or card credentials; redacts them if shared.</li>
              <li>Opt-out is honoured immediately and suppresses the number.</li>
              <li>The LLM never makes a credit decision; eligibility is labelled preliminary.</li>
            </ul>
          </div>
        </Panel>
        <Panel title="Conversation tuning" sub="stored per tenant">
          <div className="stack">
            {fields.map((f) => (
              <label key={f.key} className="row" style={{ justifyContent: "space-between" }}>{f.label}
                <input className="wv-input" style={{ width: 100 }} defaultValue={String(settings.data?.[f.key] ?? f.def)} disabled={!can("admin:manage")}
                  onBlur={(e) => put.mutate({ key: f.key, value: Number(e.target.value) })} aria-label={f.label} />
              </label>
            ))}
            {msg && <div className="notice">{msg}</div>}
            <div className="muted" style={{ fontSize: 11.5 }}>Provider and model selection is set through environment variables (STT_PROVIDER, LLM_PROVIDER, OPENAI_MODEL, …) and applied on restart, so secrets never pass through the UI.</div>
          </div>
        </Panel>
      </div>
    </AppShell>
  );
}

export function KnowledgeBase() {
  const [lang, setLang] = useState("hi-IN");
  const products = useQuery({ queryKey: ["products"], queryFn: () => api<Product[]>("/api/products") });
  const tpl = useQuery({ queryKey: ["templates", lang], queryFn: () => api<{ templates: Record<string, string> }>(`/api/playground/templates?language=${lang}`) });
  const rules = useQuery({ queryKey: ["rules"], queryFn: () => api<{ id: string; description: string; reference: string }[]>("/api/compliance/rules") });
  return (
    <AppShell title="Knowledge Base">
      <div className="wv-grid k2">
        <Panel title="Product knowledge" sub="retrieved by retrieve_product_information" bodyClass="" style={{ maxHeight: 620, overflow: "auto" }}>
          {products.data?.map((p) => (
            <div key={p.code} style={{ padding: "8px 12px", borderBottom: "1px solid #eee" }}>
              <b>{p.name}</b> <span className="muted">· {p.lender} · v{p.current_version}</span>
              <div className="muted" style={{ fontSize: 11.5 }}>Documents: {p.config.documents?.join(", ")}</div>
              {p.config.faqs?.map((f, i) => <div key={i} style={{ fontSize: 12, marginTop: 3 }}><b>Q.</b> {f.q} <b>A.</b> {f.a}</div>)}
              {p.config.disclosures?.map((d, i) => <div key={i} className="muted" style={{ fontSize: 11 }}>• {d}</div>)}
            </div>
          ))}
        </Panel>
        <div className="stack">
          <Panel title="Approved response library" sub="compliance-critical lines are always spoken verbatim" right={
            <select className="wv-select" value={lang} onChange={(e) => setLang(e.target.value)} aria-label="Language">{Object.keys(LANGS).map((l) => <option key={l} value={l}>{langName(l)}</option>)}</select>} bodyClass="" style={{ maxHeight: 420, overflow: "auto" }}>
            <table className="wv-table"><tbody>{Object.entries(tpl.data?.templates ?? {}).map(([k, v]) => <tr key={k}><td className="mono muted nowrap">{k}</td><td>{v}</td></tr>)}</tbody></table>
          </Panel>
          <Panel title="Policy rules" sub="per-sentence gate" bodyClass="">
            <table className="wv-table"><tbody>{rules.data?.map((r) => <tr key={r.id}><td className="mono nowrap">{r.id}</td><td>{r.description}<div className="muted" style={{ fontSize: 11 }}>{r.reference}</div></td></tr>)}</tbody></table>
          </Panel>
        </div>
      </div>
    </AppShell>
  );
}

export function Intelligence() {
  const [view, setView] = useState<"real" | "simulated">("simulated");
  const q = useOverview(30);
  const s = q.data?.[view];
  return (
    <AppShell title="Conversation Intelligence" actions={
      <select className="wv-select" value={view} onChange={(e) => setView(e.target.value as "real" | "simulated")} aria-label="Data set"><option value="real">Real calls</option><option value="simulated">Simulated calls</option></select>}>
      <div className="wv-grid k3">
        <Panel title="Objections"><Chart option={{ tooltip: {}, xAxis: { type: "value", minInterval: 1 }, yAxis: { type: "category", data: Object.keys(s?.objections ?? {}).map(humanize) }, series: [{ type: "bar", data: Object.values(s?.objections ?? {}), itemStyle: { color: "#a15c00" } }] }} height={260} /></Panel>
        <Panel title="Outcomes"><Chart option={pie(s?.dispositions ?? {})} height={260} /></Panel>
        <Panel title="Preliminary eligibility" sub="not lender approval"><Chart option={pie(s?.eligibility ?? {})} height={260} /></Panel>
        <Panel title="Languages"><Chart option={pie(s?.languages ?? {}, langName)} height={240} /></Panel>
        <Panel title="Turn latency" sub={view === "real" ? "measured" : "engine only"}>
          <Chart height={240} option={{ tooltip: { trigger: "axis" }, legend: { top: 0 }, xAxis: { type: "category", data: ["P50", "P95", "P99"] }, yAxis: { type: "value", name: "ms" },
            series: Object.entries(s?.latency_ms ?? {}).filter(([, v]) => v.n).map(([k, v]) => ({ name: k.replace(/_ms$/, ""), type: "bar" as const, data: [v.p50, v.p95, v.p99] })) }} />
        </Panel>
        <Panel title="Interruptions & opt-outs">
          <dl className="kv"><dt>Calls</dt><dd>{s?.calls ?? 0}</dd><dt>Interruptions</dt><dd>{s?.interruptions ?? 0}</dd><dt>Opt-outs</dt><dd>{s?.opted_out ?? 0}</dd><dt>Qualified</dt><dd>{s?.qualified ?? 0}</dd></dl>
        </Panel>
      </div>
    </AppShell>
  );
}
