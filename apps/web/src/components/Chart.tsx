import * as echarts from "echarts";
import { useEffect, useRef } from "react";

export const PALETTE = ["#2f6fde", "#127a6a", "#a15c00", "#6b7fa3", "#b3261e", "#0b1f3a", "#5b9bff", "#7aa874"];

export function Chart({ option, height = 220 }: { option: echarts.EChartsOption; height?: number }) {
  const el = useRef<HTMLDivElement>(null);
  const inst = useRef<echarts.ECharts | null>(null);
  useEffect(() => {
    if (!el.current) return;
    inst.current = echarts.init(el.current, undefined, { renderer: "canvas" });
    const ro = new ResizeObserver(() => inst.current?.resize());
    ro.observe(el.current);
    return () => { ro.disconnect(); inst.current?.dispose(); };
  }, []);
  useEffect(() => {
    inst.current?.setOption({
      color: PALETTE, textStyle: { fontFamily: "Open Sans, sans-serif", fontSize: 11 },
      grid: { left: 40, right: 12, top: 24, bottom: 28, containLabel: true }, animationDuration: 300, ...option,
    }, true);
  }, [option]);
  return <div ref={el} style={{ width: "100%", height }} />;
}
