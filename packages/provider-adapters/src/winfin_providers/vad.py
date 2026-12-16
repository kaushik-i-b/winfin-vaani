"""Voice-activity detection providers.

- EnergyVAD: dependency-free adaptive-noise-floor energy detector (default; deterministic, ~0.05 ms/frame).
- SileroVAD: Silero VAD v5 ONNX model via onnxruntime (optional extra ``vad``). Requires the model file
  (scripts/fetch_silero_vad.sh downloads it from the official snakers4/silero-vad GitHub repository).
"""

from __future__ import annotations

import os

import numpy as np

from winfin_contracts.providers import ProviderInfo, ProviderStatus, VADResult, VoiceActivityProvider


def pcm16_to_float(pcm16: bytes) -> np.ndarray:
    return np.frombuffer(pcm16, dtype="<i2").astype(np.float32) / 32768.0


class EnergyVAD(VoiceActivityProvider):
    name = "energy"

    def __init__(self, *, threshold_db: float = -42.0, ratio: float = 2.8, adapt: float = 0.02):
        self.threshold = 10 ** (threshold_db / 20)
        self.ratio = ratio
        self.adapt = adapt
        self.noise = 0.003

    def info(self) -> ProviderInfo:
        return ProviderInfo(self.name, self.kind, ProviderStatus.READY, [], "adaptive-energy-v1",
                            notes="Deterministic energy VAD with adaptive noise floor.", live_verified=True)

    def reset(self) -> None:
        self.noise = 0.003

    def process(self, pcm16: bytes, sample_rate: int) -> VADResult:
        x = pcm16_to_float(pcm16)
        if x.size == 0:
            return VADResult(False, 0.0, 0.0)
        rms = float(np.sqrt(np.mean(x * x)))
        is_speech = rms > max(self.threshold, self.noise * self.ratio)
        if not is_speech:
            self.noise = (1 - self.adapt) * self.noise + self.adapt * rms
        prob = float(min(1.0, rms / max(self.noise * self.ratio * 2, 1e-6)))
        return VADResult(is_speech, prob, rms)


class SileroVAD(VoiceActivityProvider):
    name = "silero"

    def __init__(self, model_path: str | None = None, threshold: float = 0.5):
        self.model_path = model_path or os.environ.get("SILERO_VAD_MODEL_PATH", "models/silero_vad.onnx")
        self.threshold = threshold
        self._sess = None
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros(0, dtype=np.float32)
        self._buf = np.zeros(0, dtype=np.float32)
        self._last_prob = 0.0
        self._error: str | None = None
        try:
            import onnxruntime as ort  # noqa: F401

            if os.path.exists(self.model_path):
                opts = ort.SessionOptions()
                opts.inter_op_num_threads = 1
                opts.intra_op_num_threads = 1
                self._sess = ort.InferenceSession(self.model_path, sess_options=opts,
                                                  providers=["CPUExecutionProvider"])
            else:
                self._error = f"model file not found at {self.model_path}"
        except ImportError:
            self._error = "onnxruntime not installed (install extra 'vad')"

    def info(self) -> ProviderInfo:
        return ProviderInfo(self.name, self.kind, ProviderStatus.READY if self._sess else ProviderStatus.NOT_CONFIGURED,
                            [], "silero-vad-v5", notes=self._error)

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros(0, dtype=np.float32)
        self._buf = np.zeros(0, dtype=np.float32)

    def process(self, pcm16: bytes, sample_rate: int) -> VADResult:
        x = pcm16_to_float(pcm16)
        rms = float(np.sqrt(np.mean(x * x))) if x.size else 0.0
        if self._sess is None:
            return VADResult(False, 0.0, rms)
        win, ctx = (512, 64) if sample_rate == 16000 else (256, 32)
        if self._context.size != ctx:
            self._context = np.zeros(ctx, dtype=np.float32)
        self._buf = np.concatenate([self._buf, x])
        while self._buf.size >= win:
            frame, self._buf = self._buf[:win], self._buf[win:]
            inp = np.concatenate([self._context, frame])[None, :].astype(np.float32)
            out, self._state = self._sess.run(None, {"input": inp, "state": self._state,
                                                     "sr": np.array(sample_rate, dtype=np.int64)})
            self._context = frame[-ctx:]
            self._last_prob = float(out[0][0])
        return VADResult(self._last_prob >= self.threshold, self._last_prob, rms)
