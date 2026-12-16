import { useEffect, useRef } from "react";

/** Dual-channel level history: customer above the axis, AI below. */
export function Waveform({ history, synthetic }: { history: { customer: number; ai: number }[]; synthetic?: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    const w = c.clientWidth, h = c.clientHeight;
    c.width = w * dpr; c.height = h * dpr;
    const g = c.getContext("2d")!;
    g.scale(dpr, dpr);
    g.clearRect(0, 0, w, h);
    g.fillStyle = "#f8f9fb"; g.fillRect(0, 0, w, h);
    g.strokeStyle = "#d9dee6"; g.beginPath(); g.moveTo(0, h / 2); g.lineTo(w, h / 2); g.stroke();
    const n = 160, bw = w / n, mid = h / 2;
    const data = history.slice(-n);
    const scale = (v: number) => Math.min(1, Math.sqrt(v) * 2.2) * (mid - 4);
    data.forEach((p, i) => {
      const x = (n - data.length + i) * bw;
      g.fillStyle = "#127a6a"; const a = scale(p.customer); g.fillRect(x, mid - a, Math.max(1, bw - 1), a);
      g.fillStyle = "#2f6fde"; const b = scale(p.ai); g.fillRect(x, mid, Math.max(1, bw - 1), b);
    });
    g.fillStyle = "#5d6b80"; g.font = "10px Open Sans, sans-serif";
    g.fillText("Customer", 6, 12); g.fillText("AI (Vaani)", 6, h - 5);
    if (synthetic) { g.fillStyle = "#a15c00"; g.fillText("SIMULATED LEVELS", w - 108, 12); }
  }, [history, synthetic]);
  return <canvas ref={ref} className="wave" aria-label="Dual-channel audio waveform" />;
}
