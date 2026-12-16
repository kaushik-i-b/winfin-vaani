import { useEffect, useRef, useState } from "react";
import { clock, langName, ms } from "../lib/format";
import type { TurnMetric, Utterance } from "../lib/types";

function highlight(text: string, q: string) {
  if (!q) return text;
  const i = text.toLowerCase().indexOf(q.toLowerCase());
  if (i < 0) return text;
  return <>{text.slice(0, i)}<mark>{text.slice(i, i + q.length)}</mark>{text.slice(i + q.length)}</>;
}

export function Transcript({ items, partial, metrics, showTranslation, highlightId, simulated }: {
  items: Utterance[]; partial?: Utterance | null; metrics?: TurnMetric[]; showTranslation: boolean; highlightId?: string | null; simulated?: boolean;
}) {
  const [q, setQ] = useState("");
  const [auto, setAuto] = useState(true);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (auto && ref.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [items.length, partial?.text, auto]);
  useEffect(() => {
    if (highlightId) document.getElementById(`u-${highlightId}`)?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [highlightId]);
  let customerTurn = 0;
  const list = q ? items.filter((u) => (u.text + (u.translation ?? "")).toLowerCase().includes(q.toLowerCase())) : items;
  return (
    <>
      <div className="row" style={{ padding: "6px 12px", borderBottom: "1px solid var(--wv-border)" }}>
        <input className="wv-input" placeholder="Search transcript…" value={q} onChange={(e) => setQ(e.target.value)} style={{ flex: 1 }} aria-label="Search transcript" />
        <label className="row muted" style={{ gap: 4 }}><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} />auto-scroll</label>
      </div>
      <div className="transcript" ref={ref} data-testid="transcript">
        {!list.length && !partial && <div className="empty">The conversation transcript appears here in real time.</div>}
        {list.map((u) => {
          if (u.speaker === "customer") customerTurn += 1;
          const m = u.speaker === "customer" ? metrics?.find((t) => t.turn === customerTurn) : undefined;
          return (
            <div key={u.utterance_id} id={`u-${u.utterance_id}`} className={`utt ${u.speaker} ${u.interrupted ? "interrupted" : ""} ${highlightId === u.utterance_id ? "hl" : ""}`}>
              <div className="meta">
                <span className="who">{u.speaker === "ai" ? "Vaani (AI)" : "Customer"}</span>
                <span>{clock(u.ts)}</span>
                <span>{langName(u.language)}</span>
                {u.interrupted && <span className="pill err">interrupted</span>}
                {u.source === "llm" && <span className="pill info">LLM-phrased</span>}
                {u.source === "template" && u.speaker === "ai" && <span className="pill neutral">approved template</span>}
                {u.stt_ms != null && <span className="lat">STT {ms(u.stt_ms)}</span>}
              </div>
              <div className="txt">{highlight(u.text, q)}</div>
              {showTranslation && u.translation && u.language !== "en-IN" && <div className="tr">{highlight(u.translation, q)}</div>}
              {m && (
                <div className="lat" style={{ marginTop: 3 }}>
                  {simulated ? "engine " + ms(m.engine_ms) + " (measured) · speech simulated" :
                    `response ${ms(m.e2e_ms)} · STT ${ms(m.stt_ms)} · LLM 1st token ${ms(m.llm_first_token_ms)} · TTS 1st audio ${ms(m.tts_first_audio_ms)}`}
                  {m.cancel_ms != null && ` · cancel ${ms(m.cancel_ms)}`}
                </div>
              )}
            </div>
          );
        })}
        {partial && partial.text && (
          <div className="utt customer partial"><div className="meta"><span className="who">Customer</span><span>partial…</span></div><div className="txt">{partial.text}</div></div>
        )}
      </div>
    </>
  );
}
