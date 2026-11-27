#!/usr/bin/env bash

# Run application benchmarks with GPU telemetry.

set -euo pipefail

RESULTS_ROOT="${HOME}/genai-lab-results"
RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
RESULT_DIR="${RESULTS_ROOT}/full-${RUN_ID}"

mkdir -p "$RESULT_DIR"

echo "=== PRE-BENCHMARK VALIDATION ==="

docker compose config --quiet
python3 scripts/operations/smoke-test.py

echo "=== STARTING GPU TELEMETRY ==="

TZ=UTC nvidia-smi \
  --query-gpu=timestamp,index,memory.total,memory.used,memory.free,utilization.gpu,utilization.memory,temperature.gpu,power.draw,clocks.sm,clocks.mem \
  --format=csv,nounits \
  --loop-ms=1000 \
  > "$RESULT_DIR/gpu-telemetry.csv" &

GPU_PID=$!

cleanup() {
    kill "$GPU_PID" 2>/dev/null || true
    wait "$GPU_PID" 2>/dev/null || true
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

sleep 2
kill -0 "$GPU_PID"

echo "=== STARTING APPLICATION BENCHMARK ==="

uv run --locked python \
  benchmarks/application/01-async-baseline.py \
  --concurrency 1 2 4 8 16 \
  --requests 100 \
  --warmup 32 \
  --output "$RESULT_DIR" \
  | tee "$RESULT_DIR/benchmark.log"

echo "=== BENCHMARK COMPLETE ==="
echo "Result directory: $(basename "$RESULT_DIR")"
