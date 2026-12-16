import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { AppShell, Panel, Stat } from "../components/AppShell";
import { Chart } from "../components/Chart";
import { api } from "../lib/api";
import { dur, humanize, inr, langName, ms } from "../lib/format";

type Lat = { n: number; p50: number | null; p95: number | null; p99: number | null };
type Sum = {
  calls: number; connected: number; dispositions: Record<string, number>; languages: Record<string, number>;
  products: Record<string, number>; modes: Record<string, number>; avg_duration_s: number | null;
  latency_ms: Record<string, Lat>; interruptions: number; qualified: number; opted_out: number; estimated_cost_inr: number;
  objections?: Record<string, number>; eligibility?: Record<string, number>;
};
export type Overview = { days: number; real: Sum; simulated: Sum; daily: Record<string, { real: number; simulated: number }>; live_now: number; note: string };

export function useOverview(days: number) {
  return useQuery({ queryKey: ["overview", days], queryFn: () => api<Overview>(`/api/analytics/overview?days=${days}`), refetchInterval: 15000 });
}

export function pie(data: Record<string, number>, fmt: (k: string) => string = humanize) {
  return {
    tooltip: { trigger: "item" as const },
    legend: { orient: "vertical" as const, right: 0, top: "middle", textStyle: { fontSize: 11 } },
    series: [{ type: "pie" as const, radius: ["45%", "70%"], center: ["35%", "50%"], label: { show: false },
      data: Object.entries(data).map(([k, v]) => ({ name: fmt(k), value: v })) }],
  };
}

export default function Overview() {
  const [days, setDays] = useState(30);
  const [view, setView] = useState<"real" | "simulated">("simulated");
  const q = useOverview(days);
  const d = q.data;
  const s = d?.[view];
  const lat = s?.latency_ms ?? {};
  const dailyKeys = Object.keys(d?.daily ?? {}).sort();
  return (
    <AppShell title="Executive Overview" actions={
      <div className="row">
        <select className="wv-select" value={view} onChange={(e) => setView(e.target.value as "real" | "simulated")} aria-label="Data set">
          <option value="real">Real calls (measured)</option>
          <option value="simulated">Simulated calls</option>
        </select>
        <select className="wv-select" value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Period">
          <option value={1}>Last 24 h</option><option value={7}>Last 7 days</option><option value={30}>Last 30 days</option>
        </select>
      </div>}>
      {view === "simulated" && <div className="notice warn" style={{ marginBottom: 12 }}>Showing <b>simulated</b> calls. Speech timings are synthetic; only engine processing time is measured. Switch to “Real calls” for measured provider latency.</div>}
      {view === "real" && !s?.calls && <div className="notice" style={{ marginBottom: 12 }}>No real calls in this period. Real-call metrics appear after browser-voice or Exotel calls with configured providers.</div>}
      <div className="wv-grid k4" style={{ marginBottom: 12 }}>
        <Stat label="Calls" value={s?.calls ?? "—"} sub={`${s?.connected ?? 0} connected · ${d?.live_now ?? 0} live now`} />
        <Stat label="Qualified / transferred" value={s?.qualified ?? "—"} sub={s?.calls ? `${Math.round((100 * (s.qualified ?? 0)) / s.calls)}% of calls` : undefined} />
        <Stat label="Avg duration" value={dur(s?.avg_duration_s)} sub={`${s?.interruptions ?? 0} interruptions handled`} />
        <Stat label="Estimated cost" value={inr(s?.estimated_cost_inr, 2)} sub="estimate · see Cost Analytics" />
      </div>
      <div className="wv-grid k4" style={{ marginBottom: 12 }}>
        {view === "real" ? (
          <>
            <Stat label="Response P50 / P95" value={`${ms(lat.e2e_ms?.p50)} / ${ms(lat.e2e_ms?.p95)}`} sub={`end of speech → first AI audio · n=${lat.e2e_ms?.n ?? 0}`} />
            <Stat label="STT final P50" value={ms(lat.stt_ms?.p50)} sub={`P95 ${ms(lat.stt_ms?.p95)}`} />
            <Stat label="LLM first token P50" value={ms(lat.llm_first_token_ms?.p50)} sub={`P95 ${ms(lat.llm_first_token_ms?.p95)}`} />
            <Stat label="TTS first audio P50" value={ms(lat.tts_first_audio_ms?.p50)} sub={`P95 ${ms(lat.tts_first_audio_ms?.p95)}`} />
          </>
        ) : (
          <>
            <Stat label="Engine P50 (measured)" value={ms(lat.engine_ms?.p50)} sub={`P95 ${ms(lat.engine_ms?.p95)} · n=${lat.engine_ms?.n ?? 0}`} />
            <Stat label="Barge-in cancel P50" value={ms(lat.cancel_ms?.p50)} sub="measured task cancellation" />
            <Stat label="Opted out" value={s?.opted_out ?? 0} sub="suppressed immediately" />
            <Stat label="Languages" value={Object.keys(s?.languages ?? {}).length} sub={Object.keys(s?.languages ?? {}).map(langName).join(", ")} />
          </>
        )}
      </div>
      <div className="wv-grid k3">
        <Panel title="Calls per day" sub="real vs simulated">
          <Chart option={{ tooltip: { trigger: "axis" }, legend: { top: 0 }, xAxis: { type: "category", data: dailyKeys }, yAxis: { type: "value", minInterval: 1 },
            series: [{ name: "Real", type: "bar", stack: "a", data: dailyKeys.map((k) => d!.daily[k].real) }, { name: "Simulated", type: "bar", stack: "a", data: dailyKeys.map((k) => d!.daily[k].simulated), itemStyle: { color: "#c9a25b" } }] }} />
        </Panel>
        <Panel title="Dispositions"><Chart option={pie(s?.dispositions ?? {})} /></Panel>
        <Panel title="Language distribution"><Chart option={pie(s?.languages ?? {}, langName)} /></Panel>
        <Panel title="Products discussed"><Chart option={{ tooltip: {}, xAxis: { type: "value", minInterval: 1 }, yAxis: { type: "category", data: Object.keys(s?.products ?? {}).map(humanize) }, series: [{ type: "bar", data: Object.values(s?.products ?? {}) }] }} /></Panel>
        <Panel title="Objections raised"><Chart option={{ tooltip: {}, xAxis: { type: "value", minInterval: 1 }, yAxis: { type: "category", data: Object.keys(s?.objections ?? {}).map(humanize) }, series: [{ type: "bar", data: Object.values(s?.objections ?? {}), itemStyle: { color: "#a15c00" } }] }} /></Panel>
        <Panel title="Preliminary eligibility" sub="not lender approval"><Chart option={pie(s?.eligibility ?? {})} /></Panel>
      </div>
      <div className="muted" style={{ marginTop: 10, fontSize: 11.5 }}>{d?.note}</div>
    </AppShell>
  );
}
