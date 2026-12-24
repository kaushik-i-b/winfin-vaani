import { Button } from "@salt-ds/core";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { AppShell, Panel } from "../components/AppShell";
import { api, errorText } from "../lib/api";
import { micMeter } from "../lib/browserAudio";
import { inr, LANGS, ms } from "../lib/format";

const SAMPLES: Record<string, { label: string; text: string }[]> = {
  "kn-IN": [
    { label: "Greeting + disclosure", text: "ನಮಸ್ಕಾರ, ನಾನು ಒಜ್ಜಿ, ವಿನ್‌ಫಿನ್‌ನ AI ಸಹಾಯಕಿ. ಈ ಕರೆ ಸಾಲದ ಮಾಹಿತಿಗಾಗಿ." },
    { label: "Currency", text: "ಹತ್ತು ಲಕ್ಷ ರೂಪಾಯಿಗೆ ಐದು ವರ್ಷಕ್ಕೆ ಅಂದಾಜು EMI ತಿಂಗಳಿಗೆ ಇಪ್ಪತ್ತೊಂದು ಸಾವಿರ ಒಂಬೈನೂರ ತೊಂಬತ್ತಮೂರು ರೂಪಾಯಿ." },
    { label: "Code-mixed", text: "ನಿಮ್ಮ monthly salary ಎಷ್ಟು ಅಂತ ಹೇಳ್ತೀರಾ? ಇದು ಕೇವಲ indicative calculation." },
  ],
  "gu-IN": [
    { label: "Greeting + disclosure", text: "નમસ્તે, હું ઓજ્જી છું, વિનફિનની AI સહાયક. આ કૉલ લોનની માહિતી માટે છે." },
    { label: "Currency", text: "પચ્ચીસ લાખ રૂપિયાની લોન માટે અંદાજિત EMI દર મહિને આશરે સાઠ હજાર રૂપિયા થાય." },
    { label: "Code-mixed", text: "તમારો business કેટલા વર્ષથી ચાલે છે? GST registration છે?" },
  ],
  "hi-IN": [
    { label: "Greeting + disclosure", text: "नमस्ते, मैं ओज्जी हूँ, विनफिन की AI सहायक। यह कॉल लोन की जानकारी के लिए है।" },
    { label: "Currency", text: "आठ लाख रुपये के लोन पर पाँच साल के लिए अनुमानित EMI लगभग सत्रह हज़ार पाँच सौ रुपये होगी।" },
    { label: "Code-mixed", text: "आपकी monthly income कितनी है? ये सिर्फ़ एक indicative estimate है, final approval lender देगा।" },
  ],
  "mr-IN": [
    { label: "Greeting + disclosure", text: "नमस्कार, मी ओज्जी, विनफिनची AI सहाय्यक. हा कॉल कर्जाच्या माहितीसाठी आहे." },
    { label: "Currency", text: "पंधरा लाख रुपयांच्या कर्जासाठी अंदाजे EMI दरमहा बत्तीस हजार नऊशे एकोणनव्वद रुपये." },
    { label: "Code-mixed", text: "तुमचा सध्याचा EMI किती आहे? Car loan चालू आहे का?" },
  ],
  "en-IN": [
    { label: "Greeting + disclosure", text: "Hello, I'm Ojji, an AI assistant calling on behalf of Winfin. This call is about loan information." },
    { label: "Currency", text: "For a loan of ten lakh rupees over five years, the indicative EMI is about twenty-one thousand nine hundred and ninety-three rupees a month." },
    { label: "Mixed", text: "Main samajh sakti hoon. Shall I schedule a callback tomorrow at eleven a.m.?" },
  ],
};

type Voices = { provider: string; model: string; status: string; voices: { voice_id: string; display_name: string; languages: string[]; gender?: string; style?: string }[]; defaults: Record<string, string> };
type TTSResult = { audio_wav_b64: string; voice: string; latency_ms: number; characters: number; model: string };
type Costs = { pricing: { provider: string; metric: string; unit_size: number; price: number; is_placeholder: boolean; effective_to: string | null }[] };

export default function Playground() {
  const [lang, setLang] = useState("hi-IN");
  const [voice, setVoice] = useState("");
  const [text, setText] = useState(SAMPLES["hi-IN"][0].text);
  const [pace, setPace] = useState(1);
  const [results, setResults] = useState<(TTSResult & { text: string; pace: number })[]>([]);
  const [mic, setMic] = useState(0);
  const [micOn, setMicOn] = useState(false);
  const [bargeTest, setBargeTest] = useState(false);
  const [bargeLog, setBargeLog] = useState<string | null>(null);
  const stopMic = useRef<null | (() => void)>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const voices = useQuery({ queryKey: ["voices"], queryFn: () => api<Voices>("/api/playground/voices") });
  const costs = useQuery({ queryKey: ["costs"], queryFn: () => api<Costs>("/api/analytics/costs"), retry: false });
  const ttsPrice = costs.data?.pricing.find((p) => p.provider === "sarvam" && p.metric === "characters" && !p.effective_to);
  const tts = useMutation({
    mutationFn: (v?: string) => api<TTSResult>("/api/playground/tts", { method: "POST", json: { text, language: lang, voice_id: v || voice || undefined, pace } }),
    onSuccess: (r) => { setResults((x) => [{ ...r, text, pace }, ...x].slice(0, 12)); play(r.audio_wav_b64); },
  });
  const play = (b64: string) => {
    audioRef.current?.pause();
    const a = new Audio(`data:audio/wav;base64,${b64}`);
    audioRef.current = a;
    const t0 = performance.now();
    void a.play();
    if (bargeTest) {
      setBargeLog("Speak over the audio to interrupt it…");
      const iv = setInterval(() => {
        if (a.ended) { clearInterval(iv); setBargeLog("Playback finished without interruption."); }
      }, 100);
      (a as HTMLAudioElement & { _iv?: number })._iv = iv as unknown as number;
      a.dataset.t0 = String(t0);
    }
  };
  useEffect(() => {
    if (!bargeTest || !audioRef.current || audioRef.current.paused) return;
    if (mic > 0.06) {
      const t = performance.now();
      audioRef.current.pause();
      setBargeLog(`Interrupted locally after ${Math.round(t - Number(audioRef.current.dataset.t0))} ms of playback; stop latency ${Math.round(performance.now() - t)} ms (browser-local test — the call pipeline's barge-in timing is reported per turn in the audit log).`);
    }
  }, [mic, bargeTest]);
  const toggleMic = async () => {
    if (micOn) { stopMic.current?.(); setMicOn(false); setMic(0); return; }
    try { stopMic.current = await micMeter(setMic); setMicOn(true); } catch (e) { setBargeLog(errorText(e)); }
  };
  useEffect(() => () => stopMic.current?.(), []);
  const langVoices = voices.data?.voices.filter((v) => v.languages.includes(lang)) ?? [];
  const estCost = (chars: number) => (ttsPrice ? (chars / ttsPrice.unit_size) * ttsPrice.price : null);
  const ttsReady = voices.data?.status === "ready";
  return (
    <AppShell title="Voice Playground">
      {!ttsReady && voices.data && <div className="notice warn" style={{ marginBottom: 12 }}>TTS provider <b>{voices.data.provider}</b> is <b>{voices.data.status.replace("_", " ")}</b>. Set SARVAM_API_KEY to preview real speech. The playground never substitutes simulated audio.</div>}
      <div className="wv-grid k2" style={{ gridTemplateColumns: "minmax(0,1.2fr) minmax(0,1fr)" }}>
        <Panel title="Speech synthesis" sub={voices.data ? `${voices.data.provider} · ${voices.data.model}` : ""}>
          <div className="stack">
            <div className="row">
              <select className="wv-select" value={lang} onChange={(e) => { setLang(e.target.value); setVoice(""); setText(SAMPLES[e.target.value][0].text); }} aria-label="Language">
                {Object.entries(LANGS).map(([k, v]) => <option key={k} value={k}>{v.name} ({v.native})</option>)}
              </select>
              <select className="wv-select" value={voice} onChange={(e) => setVoice(e.target.value)} aria-label="Voice">
                <option value="">Default ({voices.data?.defaults[lang] ?? "—"})</option>
                {langVoices.map((v) => <option key={v.voice_id} value={v.voice_id}>{v.display_name}{v.style ? ` · ${v.style}` : ""}</option>)}
              </select>
              <label className="row">Speed {pace.toFixed(2)}×<input type="range" min={0.5} max={2} step={0.05} value={pace} onChange={(e) => setPace(Number(e.target.value))} aria-label="Speaking speed" /></label>
            </div>
            <div className="row">{SAMPLES[lang].map((s) => <Button key={s.label} appearance="bordered" onClick={() => setText(s.text)}>{s.label}</Button>)}</div>
            <textarea className="wv-input" rows={4} value={text} onChange={(e) => setText(e.target.value)} maxLength={500} aria-label="Text to synthesise" />
            <div className="row">
              <Button sentiment="accented" onClick={() => tts.mutate(undefined)} disabled={tts.isPending || !text.trim()} data-testid="preview-tts">{tts.isPending ? "Synthesising…" : "Preview speech"}</Button>
              <span className="muted">{text.length} characters · est. {inr(estCost(text.length), 4)}{ttsPrice?.is_placeholder ? " (placeholder price)" : ""}</span>
            </div>
            {tts.error && <div className="notice err" data-testid="tts-error">{errorText(tts.error)}</div>}
          </div>
        </Panel>
        <Panel title="Microphone & interruption test" sub="local only — audio is not uploaded">
          <div className="stack">
            <div className="row"><Button onClick={toggleMic}>{micOn ? "Stop microphone" : "Test microphone"}</Button>
              <div style={{ flex: 1, height: 10, background: "#eef1f5", border: "1px solid var(--wv-border)" }}><div style={{ width: `${Math.min(100, mic * 600)}%`, height: "100%", background: mic > 0.06 ? "#127a6a" : "#9fb3cf" }} /></div>
              <span className="mono">{mic.toFixed(3)}</span></div>
            <label className="row"><input type="checkbox" checked={bargeTest} onChange={(e) => setBargeTest(e.target.checked)} disabled={!micOn} />Interruption test: stop playback when I start speaking</label>
            {bargeLog && <div className="notice">{bargeLog}</div>}
            <div className="muted" style={{ fontSize: 11.5 }}>For end-to-end interruption testing with STT/LLM/TTS, start a Browser-voice call in the Live Call Studio; each barge-in is audited with its measured cancellation time.</div>
          </div>
        </Panel>
      </div>
      <Panel title="Voice comparison" sub="measured latency per request (API round trip incl. synthesis)" style={{ marginTop: 12 }} bodyClass="">
        <div className="row" style={{ padding: 10 }}>
          <span className="muted">Synthesise the same text with each {LANGS[lang].name} voice:</span>
          <Button appearance="bordered" disabled={!ttsReady || tts.isPending} onClick={async () => { for (const v of langVoices.slice(0, 6)) { await tts.mutateAsync(v.voice_id).catch(() => undefined); } }}>Compare up to 6 voices</Button>
        </div>
        <table className="wv-table"><thead><tr><th>Voice</th><th>Model</th><th>Speed</th><th>Chars</th><th>Latency</th><th>Est. cost</th><th>Text</th><th /></tr></thead><tbody>
          {results.map((r, i) => <tr key={i}><td>{r.voice}</td><td className="mono">{r.model}</td><td>{r.pace}×</td><td>{r.characters}</td><td className="mono">{ms(r.latency_ms)}</td><td className="mono">{inr(estCost(r.characters), 4)}</td><td style={{ maxWidth: 380 }}>{r.text.slice(0, 80)}</td><td><Button appearance="transparent" onClick={() => play(r.audio_wav_b64)}>Play</Button></td></tr>)}
        </tbody></table>
        {!results.length && <div className="empty">No syntheses yet.</div>}
      </Panel>
    </AppShell>
  );
}
