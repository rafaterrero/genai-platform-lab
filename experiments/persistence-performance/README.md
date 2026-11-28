# EXP-020 — Persistence Performance Benchmark

## Status

PASS — 2026-11-28, Local GPU Lab.

## Objective

Quantify the application performance impact of
mandatory durable PostgreSQL persistence.

## Experimental design

- Identical FastAPI image: 5c3aba4.
- Shared vLLM inference service.
- Qwen3.5-4B with pinned model revision.
- NVIDIA RTX 5080.
- PostgreSQL 17.12 hardened image.
- Application-level caching disabled.
- Sequential execution of experimental conditions.
- ABBA order within each scenario.
- Two repetitions per condition.

Condition A disables persistence.
Condition B enables mandatory persistence.

Concurrency levels: 1, 2, 4, 8 and 16.

Workloads: repeated and unique within each run.

## Acceptance criteria

- Throughput regression no greater than 5%.
- HTTP P95 increase no greater than 10%.
- Zero unsuccessful generation requests.
- Exact database UUID reconciliation.
- Zero unexpected database writes.
- No service restarts during the full benchmark.

## Pilot results

- 8 benchmark runs.
- 256 measured requests.
- 128 warmup requests.
- 192 expected and confirmed database records.
- 498 GPU telemetry samples.
- All acceptance criteria passed.

## Full benchmark results

- 40 benchmark runs.
- 10 comparative scenarios.
- 4000 measured requests.
- 1280 warmup requests.
- 5280 successful generation requests.
- 2640 expected and confirmed database records.
- 4459 GPU telemetry samples.
- Zero unsuccessful generation requests.
- Zero unexpected database writes.
- No container restarts.

## Performance comparison

Positive values represent performance degradation.

| Workload | Concurrency | Throughput regression (%) | P95 increase (%) |
|---|---:|---:|---:|
| Repeated | 1 | 1.213 | 2.195 |
| Repeated | 2 | 1.075 | 2.256 |
| Repeated | 4 | 1.906 | 2.437 |
| Repeated | 8 | 0.084 | 2.919 |
| Repeated | 16 | 0.887 | 3.276 |
| Unique | 1 | 1.891 | 2.488 |
| Unique | 2 | 1.083 | 1.214 |
| Unique | 4 | 1.225 | 2.109 |
| Unique | 8 | 0.555 | 0.999 |
| Unique | 16 | 1.378 | 1.411 |

Maximum observed throughput regression: 1.906%.

Maximum observed HTTP P95 increase: 3.276%.

All ten comparative scenarios passed.

Aggregated throughput uses total successful requests
divided by the sum of measured execution durations.

Aggregated percentiles use individual request
latencies across both repetitions.

## Inference reconciliation

All measured scenarios reconciled request counts,
input tokens and output tokens against vLLM counters.

No prefix cache hits, preemptions or admission
rejections were recorded in the measured windows.

Maximum sampled GPU temperature: 65 degrees Celsius.

Maximum sampled GPU memory usage: 13342 MiB.

## Energy efficiency

Estimated GPU energy per request with persistence
enabled, using mean sampled GPU power:

| Workload | C1 (J) | C16 (J) |
|---|---:|---:|
| Repeated | 104.38 | 12.48 |
| Unique | 115.08 | 13.31 |

Values represent the mean of two run-level estimates.

They do not represent total server energy consumption.

## Database integrity

Warmup and measured request UUIDs were retained.

Every successful condition B response was matched
to its committed database record.

Condition A produced no unexpected records.

Previously recorded UUID and product identifier
mappings were preserved.

Full benchmark relation growth: 1908736 bytes.

The measurement includes relation indexes and
associated storage, but excludes WAL and total
database storage consumption.

## Limitations

Two repetitions per condition do not establish
statistical significance.

The workloads are synthetic and the benchmark
uses closed-loop concurrency.

The unique workload is unique within each run,
not across the entire experiment.

Maximum system saturation and sustained workload
stability have not been established.

GPU energy is estimated using sampled power.

HTTP latency minus pre-persistence generation latency
is not an exclusive database transaction measurement.

Connection pool ownership is independently
instrumented in EXP-021.

No production or cloud performance claims are made.

## Conclusion

Mandatory durable persistence remained below the
predefined performance regression thresholds
across every tested scenario.

The observed maximum throughput regression
was below 2%.

These measurements establish a baseline for
subsequent application-level caching experiments.

## Evidence

- results/pilot/
- results/full/

Benchmark implementation:

- benchmarks/application/02-persistence-abba.py
- benchmarks/application/analyze-persistence.py
