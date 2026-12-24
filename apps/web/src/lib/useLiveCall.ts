import { useEffect, useReducer, useRef } from "react";
import { wsUrl } from "./api";
import type { AuditEvent, CallState, CallSummary, TurnMetric, Utterance } from "./types";

export type LiveState = {
  connected: boolean;
  call: CallSummary | null;
  status: string;
  state: CallState | null;
  events: AuditEvent[];
  transcript: Utterance[];
  partial: Utterance | null;
  level: { customer: number; ai: number; synthetic?: boolean };
  levelHistory: { customer: number; ai: number }[];
  speaking: { customer: boolean; ai: boolean; processing?: boolean };
  metrics: TurnMetric[];
  ended: { reason?: string; disposition?: string; duration_s?: number } | null;
  report: string | null;
  notices: string[];
};

const initial: LiveState = {
  connected: false, call: null, status: "idle", state: null, events: [], transcript: [], partial: null,
  level: { customer: 0, ai: 0 }, levelHistory: [], speaking: { customer: false, ai: false }, metrics: [],
  ended: null, report: null, notices: [],
};

type Msg = { type: string; [k: string]: unknown };

function reducer(s: LiveState, a: { kind: "reset" } | { kind: "open"; v: boolean } | { kind: "msg"; m: Msg }): LiveState {
  if (a.kind === "reset") return initial;
  if (a.kind === "open") return { ...s, connected: a.v };
  const m = a.m;
  switch (m.type) {
    case "snapshot": {
      const call = (m.call as CallSummary) ?? null;
      const terminal = !!call && ["completed", "failed", "rejected"].includes(call.status);
      return {
        ...s, call, status: call?.status ?? (m.finalized ? "completed" : s.status),
        // a call can finish before this socket connects (e.g. instant simulation): derive the end from the snapshot
        ended: s.ended ?? (terminal ? { reason: call?.disposition ?? undefined, disposition: call?.disposition ?? undefined,
                                        duration_s: call?.duration_s ?? undefined } : null),
        state: (m.state as CallState) ?? s.state, events: (m.events as AuditEvent[]) ?? s.events,
        transcript: (m.transcript as Utterance[]) ?? s.transcript, metrics: (m.turn_metrics as TurnMetric[]) ?? s.metrics,
      };
    }
    case "audit": {
      const ev = m.event as AuditEvent;
      if (s.events.length && s.events[s.events.length - 1].sequence >= ev.sequence && s.events.some((e) => e.event_id === ev.event_id))
        return s;
      const events = s.events.length > 4000 ? [...s.events.slice(-3000), ev] : [...s.events, ev];
      return { ...s, events };
    }
    case "transcript": {
      const u = m as unknown as Utterance & { final: boolean };
      if (!u.final) return { ...s, partial: { ...u, partial: true } };
      if (s.transcript.some((t) => t.utterance_id === u.utterance_id)) return s;
      return { ...s, partial: u.speaker === "customer" ? null : s.partial, transcript: [...s.transcript, u] };
    }
    case "translation":
      return { ...s, transcript: s.transcript.map((t) => (t.utterance_id === m.utterance_id ? { ...t, translation: m.translation as string } : t)) };
    case "interrupted":
      return { ...s, transcript: s.transcript.map((t) => (t.utterance_id === m.utterance_id ? { ...t, interrupted: true } : t)) };
    case "level": {
      const lv = { customer: Number(m.customer ?? 0), ai: Number(m.ai ?? 0), synthetic: Boolean(m.synthetic) };
      const levelHistory = [...s.levelHistory.slice(-159), { customer: lv.customer, ai: lv.ai }];
      return { ...s, level: lv, levelHistory };
    }
    case "speaking":
      return { ...s, speaking: m as unknown as LiveState["speaking"] };
    case "state":
      return { ...s, state: m.state as CallState };
    case "call":
      return { ...s, status: String(m.status) };
    case "metrics": {
      const t = m.turn as TurnMetric;
      const metrics = s.metrics.filter((x) => x.turn !== t.turn);
      return { ...s, metrics: [...metrics, t].sort((a, b) => a.turn - b.turn) };
    }
    case "ended":
      return { ...s, status: "completed", ended: m as LiveState["ended"], speaking: { customer: false, ai: false } };
    case "report":
      return { ...s, report: String(m.summary ?? "") };
    case "notice":
      return { ...s, notices: [...s.notices, String(m.message)] };
    default:
      return s;
  }
}

export function useLiveCall(callId: string | null) {
  const [state, dispatch] = useReducer(reducer, initial);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    dispatch({ kind: "reset" });
    if (!callId) return;
    let stopped = false;
    let retry = 0;
    const connect = () => {
      const ws = new WebSocket(wsUrl(`/ws/calls/${callId}`));
      wsRef.current = ws;
      ws.onopen = () => { retry = 0; dispatch({ kind: "open", v: true }); };
      ws.onmessage = (e) => {
        const m = JSON.parse(e.data) as Msg;
        if (m.type !== "ping") dispatch({ kind: "msg", m });
      };
      ws.onclose = () => {
        dispatch({ kind: "open", v: false });
        if (!stopped && retry < 8) {
          retry += 1;
          setTimeout(connect, Math.min(4000, 400 * retry));
        }
      };
    };
    connect();
    return () => { stopped = true; wsRef.current?.close(); };
  }, [callId]);

  return state;
}
