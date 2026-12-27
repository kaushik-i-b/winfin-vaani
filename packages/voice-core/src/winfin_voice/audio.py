"""Audio utilities: resampling, framing, levels."""

from __future__ import annotations

import io
import math
import wave

import numpy as np


def resample_pcm16(pcm16: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Linear-interpolation resampler (adequate for 8/16/24 kHz speech conversion).
    Downsampling applies a simple moving-average anti-alias filter first."""
    if src_rate == dst_rate or not pcm16:
        return pcm16
    x = np.frombuffer(pcm16, dtype="<i2").astype(np.float32)
    if dst_rate < src_rate:
        k = max(1, int(round(src_rate / dst_rate)))
        if k > 1:
            x = np.convolve(x, np.ones(k, dtype=np.float32) / k, mode="same")
    n_out = int(math.floor(len(x) * dst_rate / src_rate))
    if n_out <= 0:
        return b""
    t = np.linspace(0, len(x) - 1, n_out, dtype=np.float64)
    y = np.interp(t, np.arange(len(x)), x)
    return np.clip(np.round(y), -32768, 32767).astype("<i2").tobytes()


def rms_level(pcm16: bytes) -> float:
    if not pcm16:
        return 0.0
    x = np.frombuffer(pcm16, dtype="<i2").astype(np.float32) / 32768.0
    return float(np.sqrt(np.mean(x * x)))


def duration_ms(pcm16: bytes, sample_rate: int) -> float:
    return len(pcm16) / 2 / sample_rate * 1000


def frames(pcm16: bytes, sample_rate: int, ms: int = 20) -> list[bytes]:
    n = int(sample_rate * ms / 1000) * 2
    return [pcm16[i : i + n] for i in range(0, len(pcm16), n)]


def pcm_to_wav(pcm16: bytes, sample_rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm16)
    return buf.getvalue()


def tone(freq: float, ms: int, sample_rate: int, amp: float = 0.3) -> bytes:
    t = np.arange(int(sample_rate * ms / 1000)) / sample_rate
    return (np.sin(2 * np.pi * freq * t) * amp * 32767).astype("<i2").tobytes()


def silence(ms: int, sample_rate: int) -> bytes:
    return b"\x00\x00" * int(sample_rate * ms / 1000)
