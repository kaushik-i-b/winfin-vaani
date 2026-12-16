import { useEffect, useRef, useState } from "react";
import { FIELD_LABELS, fieldValue, humanize, inr } from "../lib/format";
import type { CallState, Utterance } from "../lib/types";
import { Panel, StatusPill } from "./AppShell";

const ORDER = ["loan_amount", "employment_type", "monthly_income", "existing_emi", "tenure_months", "loan_purpose",
  "outstanding_amount", "current_rate", "competitor_rate", "preferred_language", "customer_intent", "callback_preference"];

const BASIS: Record<string, string> = { customer_declared: "declared", verified: "verified", calculated: "calculated" };

export function IntelPanel({ state, transcript, onSource }: { state: CallState | null; transcript: Utterance[]; onSource: (id: string) => void }) {
  const prev = useRef<Record<string, unknown>>({});
  const [flash, setFlash] = useState<Record<string, number>>({});
  useEffect(() => {
    if (!state) return;
    const changed: Record<string, number> = {};
    for (const [k, v] of Object.entries(state.fields)) {
      if (JSON.stringify(prev.current[k]) !== JSON.stringify(v.value)) changed[k] = Date.now();
      prev.current[k] = v.value;
    }
    if (Object.keys(changed).length) setFlash((f) => ({ ...f, ...changed }));
  }, [state]);
  if (!state) return <Panel title="Live intelligence"><div className="empty">Start a call to see extracted information.</div></Panel>;
  const keys = [...ORDER.filter((k) => state.fields[k]), ...Object.keys(state.fields).filter((k) => !ORDER.includes(k))];
  const quote = (id?: string | null) => transcript.find((t) => t.utterance_id === id)?.text;
  const elig = state.eligibility;
  return (
    <>
      <Panel title="Extracted information" sub="source-linked" right={<StatusPill value={state.stage} />}>
        {!keys.length && <div className="muted">Nothing extracted yet.</div>}
        {keys.map((k) => {
          const f = state.fields[k];
          const q = f.source_text ?? quote(f.source_utterance_id);
          return (
            <div key={k} className={`field ${flash[k] && Date.now() - flash[k] < 1500 ? "flash" : ""}`} data-testid={`field-${k}`}>
              <div className="n"><span>{FIELD_LABELS[k] ?? humanize(k)}</span><span className="pill neutral">{BASIS[f.basis] ?? humanize(f.basis)}</span></div>
              <div className="val">{fieldValue(k, f.value)}</div>
              {f.history && f.history.length > 0 && (
                <div className="hist">corrected from {f.history.map((h) => fieldValue(k, h.value)).join(" → ")}</div>
              )}
              {f.source_utterance_id && (
                <div className="src" onClick={() => onSource(f.source_utterance_id!)} title="Show source utterance">
                  “{(q ?? "").slice(0, 70)}{(q ?? "").length > 70 ? "…" : ""}”
                </div>
              )}
            </div>
          );
        })}
      </Panel>
      <Panel title="Assessment" sub="indicative only">
        <dl className="kv">
          <dt>Indicative EMI</dt><dd>{state.last_emi?.emi ? `${inr(state.last_emi.emi)} @ ${state.last_emi.rate}% · ${state.last_emi.tenure_months} mo` : "—"}</dd>
          <dt>Preliminary</dt><dd>{elig?.status ? <StatusPill value={elig.status} /> : "—"}</dd>
          {elig?.foir != null && <><dt>FOIR</dt><dd>{Math.round(elig.foir * 100)}%</dd></>}
          <dt>Intent</dt><dd>{humanize(state.intent)}</dd>
          <dt>Objections</dt><dd>{state.objections.length ? state.objections.map((o, i) => <span key={i} className="pill warn" style={{ marginRight: 4 }}>{humanize(o.type ?? o.kind)}</span>) : "—"}</dd>
          <dt>Missing</dt><dd>{state.missing.length ? state.missing.map(humanize).join(", ") : "None"}</dd>
          <dt>Callback</dt><dd>{state.callback_at ? fieldValue("callback_preference", state.callback_at) : "—"}</dd>
          <dt>Opt-out</dt><dd>{state.opted_out ? <span className="pill err">suppressed</span> : "No"}</dd>
        </dl>
        {elig?.disclaimer && <div className="muted" style={{ fontSize: 11, marginTop: 6 }}>{elig.disclaimer}</div>}
      </Panel>
      <Panel title="Recommended next action">
        <div data-testid="next-action">{state.recommended_next_action ?? "—"}</div>
      </Panel>
    </>
  );
}
