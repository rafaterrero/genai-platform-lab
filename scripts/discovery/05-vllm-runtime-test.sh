#!/usr/bin/env bash

set -euo pipefail

IMAGE="${1:-vllm/vllm-openai:v0.34.0}"

echo "=== CONTAINER IMAGE ==="
echo "$IMAGE"

docker image inspect "$IMAGE" \
  --format '{{json .RepoDigests}}'

docker run --rm -i \
  --pull=never \
  --network none \
  --gpus all \
  --entrypoint /usr/bin/python3 \
  "$IMAGE" - <<'PYTHON'

import torch
import vllm

from importlib.metadata import version, PackageNotFoundError

print("=== VLLM RUNTIME ===")
print(f"vLLM: {vllm.__version__}")
print(f"PyTorch: {torch.__version__}")
print(f"CUDA build: {torch.version.cuda}")
print(f"CUDA available: {torch.cuda.is_available()}")

assert torch.cuda.is_available()

print(f"GPU: {torch.cuda.get_device_name(0)}")
print(f"Compute capability: {torch.cuda.get_device_capability(0)}")
print(f"Supported architectures: {torch.cuda.get_arch_list()}")
print(f"BF16 supported: {torch.cuda.is_bf16_supported()}")

print("\n=== INFERENCE DEPENDENCIES ===")

for package in [
    "transformers",
    "triton",
    "flashinfer-python",
    "flash-attn",
    "safetensors",
]:
    try:
        print(f"{package}: {version(package)}")
    except PackageNotFoundError:
        print(f"{package}: Not installed")

print("\n=== GPU COMPUTATION ===")

a = torch.ones(
    (1024, 1024),
    device="cuda",
    dtype=torch.bfloat16
)

b = torch.ones_like(a)
c = torch.matmul(a, b)

torch.cuda.synchronize()

assert torch.all(c == 1024).item()

print("BF16 matrix multiplication: PASS")

print("\n=== VLLM PLATFORM ===")

from vllm.platforms import current_platform

print(f"Platform: {current_platform.device_type}")

assert current_platform.is_cuda()

print("\nVLLM RUNTIME TEST: PASS")

PYTHON
