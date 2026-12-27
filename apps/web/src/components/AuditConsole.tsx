import { Button } from "@salt-ds/core";
import { useEffect, useMemo, useRef, useState } from "react";
import { utcMs } from "../lib/format";
import type { AuditEvent } from "../lib/types";

export const CATEGORY_COLORS: Record<string, string> = {
  call: "#0b1f3a", compliance: "#1f7a4d", audio: "#6b7fa3", speech: "#127a6a", transcript: "#3d8b7d",
  extraction: "#a15c00", llm: "#2f6fde", tool: "#7a4fd0", policy: "#1f7a4d", playback: "#5b9bff",
  workflow: "#8a6d00", error: "#b3261e", operator: "#44526a",
};

function summary(e: AuditEvent): string {
  const d = e.data ?? {};
  if (e.tool_name) return `${e.tool_name}${e.redacted_output ? " → " + e.redacted_output.slice(0, 90) : ""}`;
  if (e.event_type.startsWith("CUSTOMER_FIELD")) return `${d.field}: ${JSON.stringify(d.value ?? d.new_value)}${d.old_value !== undefined ? ` (was ${JSON.stringify(d.old_value)})` : ""}`;
  if (e.event_type === "STAGE_CHANGED") return `${d.from} → ${d.to}`;
  if (e.event_type.startsWith("LANGUAGE")) return `${d.language ?? d.to ?? ""} ${d.confidence ? `(${d.confidence})` : ""} ${d.reason ?? ""}`;
  if (e.event_type.startsWith("POLICY")) return `${(d.rules as string[] | undefined)?.join(", ") ?? d.rule ?? ""} ${e.redacted_output?.slice(0, 80) ?? ""}`;
  if (e.error_details) return e.error_details.slice(0, 120);
  return (e.redacted_output ?? e.redacted_input ?? (Object.keys(d).filter((k) => k !== "offset_ms").slice(0, 3).map((k) => `${k}=${JSON.stringify(d[k])}`).join(" "))).slice(0, 120);
}

export function AuditConsole({ events, open, onToggle, height }: { events: AuditEvent[]; open: boolean; onToggle: () => void; height?: number }) {
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("");
  const [hidePartial, setHidePartial] = useState(true);
  const [sel, setSel] = useState<AuditEvent | null>(null);
  const [follow, setFollow] = useState(true);
  const listRef = useRef<HTMLDivElement>(null);
  const filtered = useMemo(() => events.filter((e) =>
    (!cat || e.category === cat) && (!hidePartial || e.event_type !== "TRANSCRIPT_PARTIAL") &&
    (!q || JSON.stringify(e).toLowerCase().includes(q.toLowerCase()))), [events, q, cat, hidePartial]);
  useEffect(() => {
    if (follow && listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [filtered.length, follow]);
  const exportAs = (fmt: "json" | "csv") => {
    const name = `audit-${events[0]?.call_id ?? "events"}.${fmt}`;
    let blob: Blob;
    if (fmt === "json") blob = new Blob([JSON.stringify(filtered, null, 1)], { type: "application/json" });
    else {
      const cols = ["sequence", "timestamp", "event_type", "category", "component", "provider", "model_version", "duration_ms", "status", "tool_name", "redacted_input", "redacted_output", "policy_reference", "evidence_reference", "error_details", "correlation_id", "event_id", "hash"] as const;
      const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
      blob = new Blob([[cols.join(","), ...filtered.map((e) => cols.map((c) => esc(e[c])).join(","))].join("\n")], { type: "text/csv" });
    }
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = name; a.click();
  };
  const cats = Array.from(new Set(events.map((e) => e.category))).sort();
  return (
    <div className={`audit ${open ? "open" : ""}`} style={open && height ? { height } : undefined} data-testid="audit-console">
      <div className="bar">
        <span className="ttl">Live audit stream</span>
        <span className="muted">{filtered.length} / {events.length} events · hash-chained</span>
        {open && (
          <>
            <input className="wv-input" placeholder="Search events…" value={q} onChange={(e) => setQ(e.target.value)} style={{ width: 200 }} aria-label="Search audit events" />
            <select className="wv-select" value={cat} onChange={(e) => setCat(e.target.value)} aria-label="Filter category">
              <option value="">All categories</option>
              {cats.map((c) => <option key={c}>{c}</option>)}
            </select>
            <label className="row muted" style={{ gap: 4 }}><input type="checkbox" checked={hidePartial} onChange={(e) => setHidePartial(e.target.checked)} />hide partials</label>
            <label className="row muted" style={{ gap: 4 }}><input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />follow</label>
            <Button appearance="bordered" onClick={() => exportAs("json")}>Export JSON</Button>
            <Button appearance="bordered" onClick={() => exportAs("csv")}>Export CSV</Button>
          </>
        )}
        <span style={{ marginLeft: "auto" }} />
        <Button appearance="transparent" onClick={onToggle} aria-expanded={open}>{open ? "Collapse ▾" : "Expand ▴"}</Button>
      </div>
      {open && (
        <div className="rows">
          <div className="list" ref={listRef} onScroll={(e) => {
            const t = e.currentTarget; setFollow(t.scrollHeight - t.scrollTop - t.clientHeight < 30);
          }}>
            <table className="wv-table">
              <thead><tr><th>#</th><th>UTC time</th><th>Event</th><th>Component</th><th>Provider</th><th>ms</th><th>Status</th><th>Detail</th></tr></thead>
              <tbody>
                {filtered.map((e) => (
                  <tr key={e.event_id} className={`click ${sel?.event_id === e.event_id ? "sel" : ""}`} onClick={() => setSel(e)}>
                    <td className="mono muted">{e.sequence}</td>
                    <td className="mono nowrap">{utcMs(e.timestamp)}</td>
                    <td className="nowrap"><span className="cat" style={{ background: CATEGORY_COLORS[e.category] ?? "#999" }} />{e.event_type}</td>
                    <td className="muted nowrap">{e.component}</td>
                    <td className="muted nowrap">{e.provider ?? ""}</td>
                    <td className="mono">{e.duration_ms != null ? Math.round(e.duration_ms) : ""}</td>
                    <td>{e.status !== "ok" ? <span className={`pill ${e.status === "blocked" || e.status === "error" ? "err" : "warn"}`}>{e.status}</span> : <span className="muted">ok</span>}</td>
                    <td style={{ maxWidth: 520, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{summary(e)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!filtered.length && <div className="empty">No events yet.</div>}
          </div>
          <div className="inspect">
            {sel ? (
              <>
                <div className="section-title">Event {sel.sequence} · {sel.event_type}</div>
                <pre>{JSON.stringify(sel, null, 2)}</pre>
              </>
            ) : <div className="muted">Select an event to inspect its full JSON (redacted inputs/outputs, evidence, policy reference, chain hash). Private model reasoning is never recorded.</div>}
          </div>
        </div>
      )}
    </div>
  );
}
