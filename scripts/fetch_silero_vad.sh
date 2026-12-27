#!/usr/bin/env bash
# Download the Silero VAD ONNX model (MIT licence) from the official snakers4/silero-vad repository.
# Optional: only needed for VAD_PROVIDER=silero (also install onnxruntime). Not committed to git.
set -euo pipefail
URL="${SILERO_VAD_URL:-https://raw.githubusercontent.com/snakers4/silero-vad/master/src/silero_vad/data/silero_vad.onnx}"
OUT="${SILERO_VAD_MODEL_PATH:-models/silero_vad.onnx}"
mkdir -p "$(dirname "$OUT")"
curl -fsSL "$URL" -o "$OUT.part"
mv "$OUT.part" "$OUT"
echo "Saved $OUT ($(wc -c <"$OUT") bytes)"
echo "sha256: $(sha256sum "$OUT" | cut -d' ' -f1)"
echo "(sha256 observed on 2026-12-16: f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31; upstream may update the file)"
