#!/usr/bin/env bash
# The free voice (Kokoro, Apache 2.0), about 350 MB, used when there is no Sarvam key.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .data/models
from=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
for file in kokoro-v1.0.onnx voices-v1.0.bin; do
  if [ ! -f ".data/models/$file" ]; then
    curl -fL --progress-bar -o ".data/models/$file.part" "$from/$file"
    mv ".data/models/$file.part" ".data/models/$file"
  fi
done
echo "The free voice is ready"
