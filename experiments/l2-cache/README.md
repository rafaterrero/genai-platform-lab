# Phase 3.3 — Distributed Redis L2 Cache

## Architecture

Redis provides optional shared generation caching.
PostgreSQL remains the durable source of truth.

- L1 TTL: 300 seconds.
- L2 TTL: 900 seconds.
- Redis maxmemory: 128 MiB.
- Container memory limit: 384 MiB.
- Eviction policy: allkeys-lru.
- Eight Redis connections per API replica.
- Bounded asynchronous connection acquisition.
- Operation deadline: 500 ms.
- Versioned JSON serialization.
- Conservative remaining TTL promotion.
- Private network and restricted Redis ACL.
- Redis persistence disabled.

## EXP-025 — Cross-replica validation

Eight requests completed with three original inferences
and eight independent durable deliveries.

Shared reuse, L1 promotion, Redis unavailability and
recovery were validated against real dependencies.

The regression experiment also passed after the pool fix.

## EXP-026 — Initial benchmark

291 requests completed with 103 inference operations.

Five unexpected misses were observed during the first
concurrency-16 L2 batch.

All database writes and inference counters reconciled.
The efficiency acceptance criterion failed.

Immediate rejection by the original bounded Redis pool
was identified as the leading explanation.

## Connection pool correction

Commit 74bf1ec introduced BlockingConnectionPool,
retaining eight connections and the existing deadline.

The corrected benchmark completed 291 requests with
98 original inferences and no unexpected misses.

This supports the connection contention explanation,
although the original failures were not individually
traced to pool exhaustion.

## Corrected performance results

Throughput in requests per second:

| Concurrency | Repetition | MISS | L2_HIT | L1_HIT |
|---|---:|---:|---:|---:|
| 1 | 1 | 2.516 | 121.655 | 131.447 |
| 16 | 1 | 19.776 | 295.488 | 530.605 |
| 1 | 2 | 2.510 | 134.614 | 284.715 |
| 16 | 2 | 20.289 | 493.915 | 511.800 |

P95 latency in milliseconds:

| Concurrency | Repetition | MISS | L2_HIT | L1_HIT |
|---|---:|---:|---:|---:|
| 1 | 1 | 415.699 | 12.816 | 9.153 |
| 16 | 1 | 862.340 | 90.882 | 49.323 |
| 1 | 2 | 419.372 | 16.126 | 4.204 |
| 16 | 2 | 818.151 | 49.237 | 48.288 |

193 independent inference operations were avoided
relative to one inference per HTTP request.

Real remaining-TTL promotion passed.

## Permanent deployment

Application revision: 74bf1ec.

V1 and V2 remain operational.
V2 supports MISS, L1_HIT and L2_HIT.

Promotion validation reconciled four requests,
two new generations and three durable V2 deliveries.

Redis, PostgreSQL and inference containers were unchanged.
Both candidate API containers were stopped.

Last verified database totals:

- 3990 generations.
- 1671 deliveries.

Global counts include all historical experiment runs.

## Operational requirements

Redis is managed through its independent Compose project.

The persistence-enabled API requires the Redis credential
file configuration when L2 is enabled.

The Redis network and credential files must be provisioned
before deploying the permanent API configuration.

Credentials remain outside version control.

## Quality and limitations

768 automated tests passed with 100% application
statement and branch coverage.

Secret detection and privacy checks passed.

The API vulnerability gate passed with zero blocking
findings. There are 53 residual HIGH findings without
available fixes according to the scan.

Benchmarks compare individual cache paths using short,
fixed-order workloads. Sustained saturation and statistical
significance have not been established.

Redis transport encryption is not yet implemented.
Distributed producer coordination is not yet implemented.
Simultaneous misses across replicas may duplicate inference.

Phase 3.4 addresses distributed coordination and scaling.
