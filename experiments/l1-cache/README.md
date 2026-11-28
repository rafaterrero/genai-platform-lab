# Application L1 Cache Validation

## Scope

Phase 3.2 validates process-local application caching,
bounded single-flight coordination and independent durable
generation deliveries in the Local GPU Lab.

Application revision: `94e6c5c`.

V1 remains uncached and preserves its original API contract.

## EXP-023: Functional validation

The candidate and promoted API independently processed
19 HTTP requests with:

- 3 actual inference operations.
- 18 independent V2 deliveries.
- 1 cold miss followed by an L1 hit.
- 16 concurrent equivalent requests resulting in
  1 miss and 15 coalesced consumers.
- Successful uncached V1 regression validation.
- Exact database identifier and vLLM token reconciliation.
- Historical database records preserved.

The concurrent scenario avoided 15 of 16 independent
inference operations, a reduction of 93.75%.

## EXP-024: Matched ABBA benchmark

The same application image, V2 endpoint, inference model
and persistence configuration were used in both conditions.
Only application L1 caching was enabled or disabled.

The experiment included two repetitions per condition,
concurrency levels 1 and 16, and repeated and unique workloads.

768 measured requests and 256 warmup requests completed.
All 1024 deliveries and 772 actual inference operations
were reconciled.

### Repeated workload

| Concurrency | Disabled req/s | L1 req/s | Multiplier |
|---|---:|---:|---:|
| 1 | 2.456 | 179.430 | 73.05x |
| 16 | 20.645 | 558.742 | 27.06x |

| Concurrency | Disabled P95 | L1 P95 | Reduction |
|---|---:|---:|---:|
| 1 | 419.803 ms | 9.621 ms | 97.71% |
| 16 | 810.346 ms | 82.911 ms | 89.77% |

### Unique workload

| Concurrency | Throughput change | P95 change |
|---|---:|---:|
| 1 | -0.016% | -0.006% |
| 16 | +0.948% | -0.287% |

No material regression was observed for unique workloads
within the tested conditions.

The repeated-workload C16 P95 reduction missed the 90%
target by 0.232 percentage points. This deviation is
accepted for the laboratory milestone and remains recorded.

The remaining performance acceptance targets passed.

## Persistence failure and recovery

The candidate database network was disconnected while
an eligible generation remained available in L1.

The attempted cached delivery returned HTTP 500 with
PERSISTENCE_COMMIT_UNKNOWN.

Independent database inspection confirmed no additional writes
during the failed delivery.

Network connectivity was restored without container restarts.
The original generation was reused successfully, with
no additional inference operations.

This experiment does not establish a general exactly-once
delivery guarantee or prove every ambiguous commit scenario.

## Permanent promotion

The validated application image was promoted with V2 and L1
explicitly enabled.

The previous application image and configuration were retained
for rollback. The database migration is additive and is not
reversed during application rollback.

PostgreSQL and inference container identities were unchanged.
The candidate API was stopped following successful promotion.

## Quality gates

- 725 automated tests passed.
- 100% application statement and branch coverage.
- Secret detection and privacy validation passed.
- Container vulnerability policy: zero blocking findings.

Coverage and vulnerability gate success do not establish
the absence of defects or all security risks.

## Limitations

- Single-flight coordination remains process-local.
- Cache memory consumption is estimated, not a measured RSS bound.
- Authorization scope is laboratory configuration, not tenant authentication.
- Two repetitions per condition do not establish statistical significance.
- Sustained saturation and energy consumption were not measured.
- Cache-hit database latency remains an optimization opportunity;
  its contribution to the measured C16 tail latency is not isolated.

Distributed Redis L2 caching and multi-replica validation
remain future work.
