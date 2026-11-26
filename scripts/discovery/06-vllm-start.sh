#!/usr/bin/env bash

set -euo pipefail

IMAGE="vllm/vllm-openai@sha256:20fdb089454afbb324efa4110a2c025ff7b27cc1a086e07aa580b18df8ad1ce1"

MODEL="${1:-Qwen/Qwen3.5-4B}"
CONTAINER="genai-lab-vllm"
VOLUME="genai-lab-model-cache"
PORT="${VLLM_PORT:-18000}"

EXTRA_ARGS=()

case "$MODEL" in
    Qwen/Qwen3.5-4B)
        EXTRA_ARGS+=(
            --language-model-only
            --reasoning-parser qwen3
        )
        ;;
    Qwen/Qwen3-4B-Instruct-2507)
        ;;
    *)
        echo "Unsupported model: $MODEL"
        exit 1
        ;;
esac

echo "=== MODEL SERVING CONFIGURATION ==="
echo "Model: $MODEL"
echo "Precision: BF16"
echo "Maximum context: 4096"
echo "GPU memory utilization: 0.85"

docker volume create "$VOLUME"

docker run -d \
  --pull=never \
  --name "$CONTAINER" \
  --restart=no \
  --gpus all \
  --shm-size=2g \
  -p "127.0.0.1:${PORT}:8000" \
  -v "${VOLUME}:/root/.cache/huggingface" \
  -e HF_HUB_DISABLE_TELEMETRY=1 \
  "$IMAGE" \
  "$MODEL" \
  --served-model-name retail-description-model \
  --dtype bfloat16 \
  --max-model-len 4096 \
  --max-num-seqs 16 \
  --gpu-memory-utilization 0.85 \
  --generation-config vllm \
  "${EXTRA_ARGS[@]}"

