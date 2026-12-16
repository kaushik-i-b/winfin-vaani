/**
 * Browser voice (Mode B): microphone → 16 kHz PCM16 frames over WebSocket; AI audio (PCM16 16 kHz)
 * is scheduled gap-free and cleared instantly on {"type":"clear"} (barge-in).
 */
const WORKLET = `
class Down extends AudioWorkletProcessor {
  constructor(){ super(); this.ratio = sampleRate / 16000; this.acc = []; this.pos = 0; }
  process(inputs){
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    // linear-interpolation resampler to 16 kHz
    let i = this.pos;
    while (i < ch.length - 1) {
      const k = Math.floor(i), f = i - k;
      this.acc.push(ch[k] * (1 - f) + ch[k + 1] * f);
      i += this.ratio;
    }
    this.pos = i - ch.length;
    if (this.pos < 0) this.pos = 0;
    while (this.acc.length >= 320) {
      const frame = this.acc.splice(0, 320);
      const pcm = new Int16Array(320);
      let sum = 0;
      for (let j = 0; j < 320; j++) { const v = Math.max(-1, Math.min(1, frame[j])); pcm[j] = v * 0x7fff; sum += v*v; }
      this.port.postMessage({ pcm: pcm.buffer, rms: Math.sqrt(sum/320) }, [pcm.buffer]);
    }
    return true;
  }
}
registerProcessor('down16k', Down);
`;

export type VoiceSession = {
  stop: () => void;
  setMicMuted: (m: boolean) => void;
};

export async function startVoiceSession(opts: {
  url: string;
  onLevel?: (mic: number, ai: number) => void;
  onMessage?: (m: Record<string, unknown>) => void;
  onClose?: (reason: string) => void;
}): Promise<VoiceSession> {
  const media = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
  });
  const ctx = new AudioContext();
  const blobUrl = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
  await ctx.audioWorklet.addModule(blobUrl);
  const src = ctx.createMediaStreamSource(media);
  const node = new AudioWorkletNode(ctx, "down16k");
  src.connect(node);
  const ws = new WebSocket(opts.url);
  ws.binaryType = "arraybuffer";
  let muted = false;
  let playHead = 0;
  let aiLevel = 0;
  const sources = new Set<AudioBufferSourceNode>();

  node.port.onmessage = (e) => {
    const { pcm, rms } = e.data as { pcm: ArrayBuffer; rms: number };
    if (ws.readyState === WebSocket.OPEN && !muted) ws.send(pcm);
    opts.onLevel?.(muted ? 0 : rms, ctx.currentTime < playHead ? aiLevel : 0);
  };

  const clear = () => {
    sources.forEach((s) => { try { s.stop(); } catch { /* already stopped */ } });
    sources.clear();
    playHead = ctx.currentTime;
  };

  ws.onmessage = (e) => {
    if (typeof e.data === "string") {
      const m = JSON.parse(e.data);
      if (m.type === "clear") clear();
      opts.onMessage?.(m);
      return;
    }
    const pcm = new Int16Array(e.data as ArrayBuffer);
    if (!pcm.length) return;
    const buf = ctx.createBuffer(1, pcm.length, 16000);
    const ch = buf.getChannelData(0);
    let sum = 0;
    for (let i = 0; i < pcm.length; i++) { ch[i] = pcm[i] / 0x8000; sum += ch[i] * ch[i]; }
    aiLevel = Math.sqrt(sum / pcm.length);
    const s = ctx.createBufferSource();
    s.buffer = buf;
    s.connect(ctx.destination);
    const at = Math.max(ctx.currentTime + 0.02, playHead);
    s.start(at);
    playHead = at + buf.duration;
    sources.add(s);
    s.onended = () => sources.delete(s);
  };
  ws.onclose = (e) => opts.onClose?.(e.reason || "closed");

  return {
    stop: () => {
      try { if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "hangup" })); } catch { /* ignore */ }
      ws.close();
      clear();
      media.getTracks().forEach((t) => t.stop());
      node.disconnect();
      void ctx.close();
      URL.revokeObjectURL(blobUrl);
    },
    setMicMuted: (m) => { muted = m; },
  };
}

/** Microphone level meter only (Voice Playground mic test). Nothing is sent anywhere. */
export async function micMeter(onLevel: (rms: number) => void): Promise<() => void> {
  const media = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true } });
  const ctx = new AudioContext();
  const an = ctx.createAnalyser();
  an.fftSize = 1024;
  ctx.createMediaStreamSource(media).connect(an);
  const data = new Float32Array(an.fftSize);
  let raf = 0;
  const tick = () => {
    an.getFloatTimeDomainData(data);
    let s = 0;
    for (const v of data) s += v * v;
    onLevel(Math.sqrt(s / data.length));
    raf = requestAnimationFrame(tick);
  };
  tick();
  return () => { cancelAnimationFrame(raf); media.getTracks().forEach((t) => t.stop()); void ctx.close(); };
}
