import { Button } from "@salt-ds/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useState } from "react";
import { AppShell, Panel, StatusPill } from "../components/AppShell";
import { api, errorText } from "../lib/api";
import { dt } from "../lib/format";
import { useAuth } from "../lib/store";

type ProviderRow = { name: string; kind: string; status: string; model: string; capabilities: string[]; languages: string[]; notes: string; active: boolean; live_verified: boolean };
type Providers = { providers: ProviderRow[]; active: Record<string, string>; models: Record<string, string>; infrastructure: Record<string, string | boolean | null>; flags: Record<string, string | boolean | number>; note: string };

const SETUP: { title: string; env: string[]; doc: string }[] = [
  { title: "Sarvam AI (STT Saaras v4, TTS Bulbul v4 Flash, translation)", env: ["SARVAM_API_KEY", "SARVAM_STT_MODEL=saaras:v4", "SARVAM_TTS_MODEL=bulbul:v4-flash"], doc: "docs/SARVAM_SETUP.md" },
  { title: "OpenAI or Gemini (conversation phrasing)", env: ["LLM_PROVIDER=openai|gemini|rules", "OPENAI_API_KEY / OPENAI_MODEL", "GEMINI_API_KEY / GEMINI_MODEL"], doc: "docs/PROVIDERS.md" },
  { title: "Exotel AgentStream (real phone calls)", env: ["EXOTEL_ACCOUNT_SID", "EXOTEL_API_KEY", "EXOTEL_API_TOKEN", "EXOTEL_CALLER_ID", "EXOTEL_REGION=in", "PUBLIC_BASE_URL (https)", "PUBLIC_WEBSOCKET_URL (wss)", "ALLOWED_TEST_NUMBERS", "ENABLE_REAL_CALLS=true"], doc: "docs/EXOTEL_SETUP.md" },
  { title: "AssemblyAI (optional, English-only streaming STT)", env: ["ASSEMBLYAI_API_KEY", "STT_PROVIDER=assemblyai"], doc: "docs/PROVIDERS.md" },
  { title: "Silero VAD (optional)", env: ["VAD_PROVIDER=silero", "scripts/fetch_silero_vad.sh", "pip install onnxruntime"], doc: "docs/PROVIDERS.md" },
];

export function Integrations() {
  const can = useAuth((s) => s.can);
  const q = useQuery({ queryKey: ["providers"], queryFn: () => api<Providers>("/api/providers") });
  const [tests, setTests] = useState<Record<string, { ok: boolean; detail?: string; error?: string; ms?: number }>>({});
  const test = useMutation({ mutationFn: (k: string) => api<{ ok: boolean; detail?: string; error?: string; ms?: number }>(`/api/providers/${k}/test`, { method: "POST" }), onSuccess: (r, k) => setTests((t) => ({ ...t, [k]: r })), onError: (e, k) => setTests((t) => ({ ...t, [k]: { ok: false, error: errorText(e) } })) });
  const inbound = useMutation({ mutationFn: () => api<{ url: string; note: string }>("/api/telephony/inbound-url") });
  const d = q.data;
  const groups = ["telephony", "stt", "tts", "llm", "translation", "vad", "storage", "notification"];
  return (
    <AppShell title="Integrations">
      <div className="notice" style={{ marginBottom: 12 }}>{d?.note}</div>
      <div className="wv-grid k4" style={{ marginBottom: 12 }}>
        {(["stt", "tts", "llm", "translation"] as const).map((k) => (
          <Panel key={k} title={k.toUpperCase()} sub={d?.active[k] ?? (k === "translation" ? "sarvam" : "")} right={can("agents:manage") && <Button appearance="bordered" onClick={() => test.mutate(k)} disabled={test.isPending}>Test live</Button>}>
            {tests[k] ? (tests[k].ok ? <div className="pill ok">OK · {tests[k].ms} ms · {tests[k].detail}</div> : <div className="notice err" style={{ fontSize: 11.5 }}>{tests[k].error}</div>) : <span className="muted">Runs one real request against the provider.</span>}
          </Panel>
        ))}
      </div>
      <Panel title="Providers" sub="adapters behind modular interfaces" bodyClass="">
        <table className="wv-table" data-testid="provider-table"><thead><tr><th>Kind</th><th>Provider</th><th>Status</th><th>Model / API</th><th>Languages</th><th>Live verified</th><th>Notes</th></tr></thead><tbody>
          {groups.flatMap((g) => d?.providers.filter((p) => p.kind === g) ?? []).concat(d?.providers.filter((p) => !groups.includes(p.kind)) ?? []).map((p) => (
            <tr key={p.kind + p.name}>
              <td className="muted">{p.kind}</td>
              <td><b>{p.name}</b> {p.active && <span className="pill info">active</span>}</td>
              <td><StatusPill value={p.status} /></td>
              <td className="mono" style={{ maxWidth: 220 }}>{p.model}</td>
              <td style={{ maxWidth: 140 }}>{p.languages?.join(", ")}</td>
              <td>{p.live_verified ? <span className="pill ok">yes</span> : <span className="pill warn">pending</span>}</td>
              <td className="muted" style={{ maxWidth: 420, fontSize: 11.5 }}>{p.notes}</td>
            </tr>
          ))}
        </tbody></table>
      </Panel>
      <div className="wv-grid k2" style={{ marginTop: 12 }}>
        <Panel title="Infrastructure & flags">
          <dl className="kv">
            {Object.entries(d?.infrastructure ?? {}).map(([k, v]) => <Fragment key={k}><dt>{k.replace(/_/g, " ")}</dt><dd>{String(v ?? "—")}</dd></Fragment>)}
            {Object.entries(d?.flags ?? {}).map(([k, v]) => <Fragment key={k}><dt>{k.replace(/_/g, " ")}</dt><dd>{String(v)}</dd></Fragment>)}
          </dl>
          {can("admin:manage") && <div style={{ marginTop: 8 }}><Button appearance="bordered" onClick={() => inbound.mutate()}>Generate Exotel inbound stream URL</Button>{inbound.data && <div className="mono" style={{ wordBreak: "break-all", marginTop: 6 }}>{inbound.data.url}<div className="muted">{inbound.data.note}</div></div>}</div>}
        </Panel>
        <Panel title="Setup checklist">
          {SETUP.map((s) => <div key={s.title} style={{ marginBottom: 10 }}><b>{s.title}</b><div className="mono muted" style={{ fontSize: 11 }}>{s.env.join("  ·  ")}</div><div className="muted" style={{ fontSize: 11 }}>Guide: {s.doc}</div></div>)}
        </Panel>
      </div>
    </AppShell>
  );
}

export function Administration() {
  const qc = useQueryClient();
  const users = useQuery({ queryKey: ["users"], queryFn: () => api<{ id: string; email: string; name: string; role: string; active: boolean; last_login_at: string | null }[]>("/api/users") });
  const roles = useQuery({ queryKey: ["roles"], queryFn: () => api<{ name: string; description: string; permissions: string[] }[]>("/api/roles") });
  const [f, setF] = useState({ email: "", name: "", role: "operator", password: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const add = useMutation({ mutationFn: () => api("/api/users", { method: "POST", json: f }), onSuccess: () => { setMsg("User created."); qc.invalidateQueries({ queryKey: ["users"] }); }, onError: (e) => setMsg(errorText(e)) });
  return (
    <AppShell title="Administration">
      <div className="wv-grid k2">
        <Panel title="Users" bodyClass="">
          <table className="wv-table"><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Last login</th></tr></thead><tbody>
            {users.data?.map((u) => <tr key={u.id}><td>{u.name}</td><td>{u.email}</td><td><span className="pill neutral">{u.role}</span></td><td>{dt(u.last_login_at)}</td></tr>)}
          </tbody></table>
          <div className="stack" style={{ padding: 12 }}>
            <div className="section-title">Add user</div>
            <div className="row">
              <input className="wv-input" placeholder="Name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
              <input className="wv-input" placeholder="Email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
              <select className="wv-select" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{roles.data?.map((r) => <option key={r.name}>{r.name}</option>)}</select>
              <input className="wv-input" type="password" placeholder="Password (10+ chars)" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
              <Button onClick={() => add.mutate()}>Create</Button>
            </div>
            {msg && <div className="notice">{msg}</div>}
          </div>
        </Panel>
        <Panel title="Roles & permissions" bodyClass="">
          <table className="wv-table"><tbody>{roles.data?.map((r) => <tr key={r.name}><td><b>{r.name}</b></td><td style={{ fontSize: 11.5 }}>{r.permissions.join(", ")}</td></tr>)}</tbody></table>
        </Panel>
      </div>
    </AppShell>
  );
}
