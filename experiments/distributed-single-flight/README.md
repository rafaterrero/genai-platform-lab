# Phase 3.4 — Distributed Single-flight and Scaling

## Implementation

- Atomic Redis leases using SET NX PX.
- Conditional owner-safe release using SET IFEQ PX.
- Unique producer ownership.
- Default lease lifetime: 100 seconds.
- Bounded distributed wait: 5 seconds.
- Polling interval: 75 milliseconds.
- Local single-flight retained.
- Redis connection limit: eight per API replica.
- Controlled fallback when Redis is unavailable.
- HTTP 503 when distributed contention exceeds the wait deadline.

Original generation persistence remains mandatory before
cache publication. Each successful V2 response confirms
an independent durable delivery.

## EXP-027 — Equivalent concurrent requests

| Replicas | Requests | Inferences | Batch duration |
|---:|---:|---:|---:|
| 1 | 16 | 1 | 477 ms |
| 2 | 32 | 1 | 463 ms |
| 4 | 64 | 1 | 519 ms |

112 independent deliveries required three actual inferences.
109 independent inference operations were avoided.

The four-replica scenario achieved a 98.44% reduction
relative to independent inference for every request.

## EXP-028 — Resilience and unique workloads

- Orphaned lease recovery: 3.648 seconds.
- Controlled contention rejection: HTTP 503 after 5.006 seconds.
- No database writes from the rejected request.
- 194 successful requests and 194 original inferences.
- Historical records and inference counters reconciled.
- Redis failure and recovery regression passed.

### Unique workload results

| Replicas | Concurrency | Throughput req/s | P95 ms |
|---:|---:|---:|---:|
| 1 | 16 | 16.295 | 1034.317 |
| 2 | 32 | 16.960 | 2174.284 |
| 4 | 64 | 16.477 | 3778.723 |

Increasing API replicas and concurrency did not materially
increase unique-workload throughput. Tail latency increased.

These observations are consistent with a shared inference
capacity bottleneck, but do not isolate its exact cause.

API horizontal scaling alone does not establish independent
inference capacity scaling.

## Permanent promotion

Application revision: a147e85.

32 equivalent concurrent requests across two replicas
required one inference and 32 durable deliveries.

PostgreSQL, Redis and inference containers remained unchanged.

All four candidate API containers were stopped.

Last verified database totals:

- 4191 generations.
- 2017 deliveries.

## Quality gates

- 787 automated tests passed.
- 100% application statement and branch coverage.
- Secret detection and privacy validation passed.
- Container vulnerability policy passed.

## Limitations

Coordination is best effort, not strict distributed exclusion.

Lease eviction, expiration, network partition or Redis failure
may permit duplicate producers.

Orphan recovery used synthetic short-lived leases rather
than abrupt termination during real inference.

Exactly-once inference is not guaranteed.

SET IFEQ requires Redis 8.4 or later. Compatibility with
the selected Azure caching service must be verified.

Four candidate replicas plus the permanent API have a
nominal combined PostgreSQL pool capacity of 35 connections,
within the current runtime role limit of 40.

Sustained saturation and independent GPU scaling remain
future validation work.

## Next phase

Phase 3.5 — Provider Independence.
