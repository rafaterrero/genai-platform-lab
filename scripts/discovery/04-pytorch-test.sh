#!/usr/bin/env bash

set -euo pipefail

IMAGE="pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime"

docker run --rm -i \
  --pull=never \
  --network none \
  --gpus all \
  "$IMAGE" python - <<'PYTHON'

import torch
import time

print("=== PYTORCH ENVIRONMENT ===")
print(f"PyTorch version: {torch.__version__}")
print(f"CUDA build: {torch.version.cuda}")
print(f"cuDNN version: {torch.backends.cudnn.version()}")
print(f"CUDA available: {torch.cuda.is_available()}")

assert torch.cuda.is_available(), "CUDA unavailable"

print(f"GPU: {torch.cuda.get_device_name(0)}")
print(f"Compute capability: {torch.cuda.get_device_capability(0)}")
print(f"Supported architectures: {torch.cuda.get_arch_list()}")
print(f"BF16 supported: {torch.cuda.is_bf16_supported()}")

device = torch.device("cuda:0")

print("\n=== TEST 1 - TENSOR OPERATIONS ===")

a = torch.tensor([21.0], device=device)
b = torch.tensor([21.0], device=device)
result = (a + b).item()

assert result == 42.0

print(f"Result: {result}")
print("Tensor operations: PASS")

print("\n=== TEST 2 - MATRIX MULTIPLICATION ===")

a = torch.ones((1024, 1024), device=device)
b = torch.ones((1024, 1024), device=device)

c = torch.matmul(a, b)

torch.cuda.synchronize()

assert torch.all(c == 1024).item()

print("Matrix multiplication: PASS")

del a, b, c

print("\n=== TEST 3 - BFLOAT16 OPERATIONS ===")

a = torch.ones(
    (1024, 1024),
    device=device,
    dtype=torch.bfloat16
)

b = torch.ones_like(a)
c = torch.matmul(a, b)

torch.cuda.synchronize()

assert torch.all(c == 1024).item()

print(f"Output dtype: {c.dtype}")
print("BF16 matrix multiplication: PASS")

del a, b, c

print("\n=== TEST 4 - GPU EXECUTION TIMING ===")

a = torch.randn(
    (4096, 4096),
    device=device,
    dtype=torch.bfloat16
)

b = torch.randn_like(a)

# Warm-up
for _ in range(5):
    c = torch.matmul(a, b)

torch.cuda.synchronize()

iterations = 20
start = time.perf_counter()

for _ in range(iterations):
    c = torch.matmul(a, b)

torch.cuda.synchronize()

elapsed = time.perf_counter() - start

print(f"Iterations: {iterations}")
print(f"Average execution: {elapsed / iterations * 1000:.3f} ms")

print("\n=== GPU MEMORY ===")
print(f"Allocated: {torch.cuda.memory_allocated() / 1024**2:.2f} MiB")
print(f"Reserved: {torch.cuda.memory_reserved() / 1024**2:.2f} MiB")

print("\nOVERALL TEST: PASS")

PYTHON
