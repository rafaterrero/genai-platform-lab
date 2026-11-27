# EXP-018 — Application Cache Disabled Performance Baseline

Date: 2026-11-27
Status: PASS

## Objective

Establish a reproducible application performance baseline
before introducing persistence and multi-layer response caching.

## Environment

- Local GPU lab.
- NVIDIA RTX 5080, 16303 MiB reported VRAM.
- Qwen3.5-4B, BF16.
- vLLM 0.34.0.
- FastAPI application deployed with Docker Compose.
- Python benchmark client using HTTPX 0.29.0.
- Maximum active inference sequences: 16.
- Maximum model context length: 4096.
- Application response caching disabled.
- Inference prefix caching enabled.
- Effective attention block size: 576 tokens.

## Methodology

Closed-loop asynchronous workload with shared HTTP
connection pools.

Two deterministic synthetic workloads:

- Repeated product descriptions.
- Unique product attributes.

Concurrency levels: 1, 2, 4, 8 and 16.

Each scenario contains:

- 32 warmup requests.
- 100 measured requests.

Total measured requests: 1000.
Total warmup requests: 320.

GPU telemetry sampled approximately once per second.

Inference counters captured before and after each
measurement window.

## Results

| Concurrency | Repeated req/s | Unique req/s | Repeated P95 ms | Unique P95 ms |
|---:|---:|---:|---:|---:|
| 1 | 2.528 | 2.344 | 404.167 | 442.147 |
| 2 | 4.769 | 4.411 | 428.381 | 467.699 |
| 4 | 8.657 | 8.011 | 467.652 | 514.455 |
| 8 | 13.800 | 12.962 | 572.299 | 618.655 |
| 16 | 20.294 | 19.163 | 772.322 | 814.779 |

## Inference throughput

| Concurrency | Repeated output tok/s | Unique output tok/s |
|---:|---:|---:|
| 1 | 85.967 | 87.223 |
| 2 | 161.578 | 163.723 |
| 4 | 287.833 | 296.551 |
| 8 | 468.778 | 481.012 |
| 16 | 687.562 | 710.574 |

## Estimated GPU energy per request

| Concurrency | Repeated J/request | Unique J/request |
|---:|---:|---:|
| 1 | 104.196 | 114.363 |
| 2 | 48.684 | 53.575 |
| 4 | 26.386 | 29.735 |
| 8 | 17.597 | 19.151 |
| 16 | 11.951 | 13.977 |

## Reliability and integrity

- 1000 successful measured requests.
- Zero observed application errors.
- Zero inference preemptions.
- Zero admission rejections.
- All ten scenarios reconciled successfully.
- HTTP request counts matched inference request counters.
- HTTP input and output token totals matched engine counters.
- 278 GPU telemetry records captured.

## Prefix caching

Prefix caching was enabled but produced no observed hits
for either workload.

The effective attention block size was 576 tokens,
while the repeated workload contained 277 input tokens.

Prompt length relative to cache block size is a plausible
explanation, but causality has not been experimentally isolated.

## Engineering findings

Increasing concurrency from one to sixteen increased
HTTP throughput approximately eightfold.

The maximum observed P95 remained below one second.

Estimated GPU energy per successful request decreased
substantially as concurrency increased.

Decode remained the dominant internal latency component.

The engine reported approximately 26.8 percent KV cache
occupancy with sixteen active requests in sampled logs.

No evidence of KV cache exhaustion was observed.

## Reproducibility

Run the benchmark:

    ./scripts/operations/run-benchmark.sh

Analyze the generated result directory:

    uv run --locked python \
      benchmarks/application/analyze-baseline.py \
      <result-directory>

## Evidence

- results/summary.json
- results/consolidated-analysis.csv
- results/gpu-telemetry.csv
- results/requests/

## Limitations

- Single full experimental run.
- Fixed scenario ordering.
- Short measurement windows at high concurrency.
- Closed-loop rather than open-loop load.
- Exploratory extreme latency percentiles.
- Synthetic workloads with limited product diversity.
- Output token counts vary between scenarios.
- Model revision not yet pinned.
- GPU energy estimated from sampled mean power.
- Only five GPU samples in each C16 measurement window.
- Server-wide electrical consumption not measured.
- Hardware-level bottleneck not conclusively identified.
- Maximum sustainable throughput not established.
- No production performance guarantees.

## Next phase

Introduce PostgreSQL persistence, measure its incremental
cost, and subsequently implement L1 and L2 response caches.

## Engineering incident: INC-004

### CSV line-ending incompatibility

Python CSV writers generated CRLF line endings by default.

Git whitespace validation reported trailing whitespace
in the experimental CSV files.

### Resolution

- Explicit LF line terminators in benchmark CSV writers.
- Normalized repository copies of experimental CSV files.
- Verified identical parsed CSV records before and after
  normalization.
- Preserved original experimental files outside the repository.
- Introduced repository-level line-ending policy.

Eleven CSV files were normalized.

The GPU telemetry CSV required no modification.

All 1000 individual request measurements, ten consolidated
scenario records and 278 GPU telemetry records were preserved.

### Additional quality improvements

Ruff pre-commit hooks were extended to cover all staged
Python files, including operational and benchmark scripts.

The legacy sequential benchmark was reformatted without
intentional changes to its execution logic.
