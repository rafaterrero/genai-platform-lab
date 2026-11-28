# EXP-021 — Concurrent Database Connection Ownership

## Status

PASS — 2026-11-28, Local GPU Lab.

## Objective

Validate request-scoped database connection
ownership during concurrent real GPU inference.

## Methodology

- Application image: 5c3aba4.
- Real vLLM inference.
- Real PostgreSQL persistence.
- SQLAlchemy checkout and checkin events.
- ContextVar-based request correlation.
- Instrumented application service and repository.
- Independent ephemeral application process.
- No changes to the production application image.

The experiment used:

- 16 concurrent generation requests.
- 32 warmup requests.
- 128 measured requests.
- Pool size: 5.
- Maximum overflow: 2.

## Results

- 160 successful generations.
- 160 database checkouts.
- 160 corresponding checkins.
- Zero ownership violations.
- Peak connection ownership during warmup: 7.
- Peak connection ownership during measurement: 6.
- 146 checkouts while other inferences were active.
- Successful engine disposal.
- Exact database UUID reconciliation.
- No permanent or benchmark container restarts.

## Measured latency distributions

All values are in milliseconds.

| Operation | Mean | P50 | P95 | P99 | Maximum |
|---|---:|---:|---:|---:|---:|
| Inference | 725.188 | 735.938 | 787.604 | 793.654 | 794.356 |
| Repository save | 10.888 | 10.642 | 17.852 | 21.081 | 21.408 |
| Pre-checkout interval | 3.556 | 2.673 | 10.001 | 12.719 | 14.034 |
| Connection ownership | 6.968 | 6.687 | 11.070 | 15.166 | 15.513 |

## Request-level invariants

Every tested request satisfied the following order:

1. Inference starts.
2. Inference completes.
3. Repository save starts.
4. Database connection is checked out.
5. Database connection is checked in.
6. Repository save completes.
7. Generation completes.

No request owned a database connection during
its own inference operation.

Other requests were allowed to use database
connections concurrently.

All checked-out connections were released
at the end of each experimental phase.

## Database reconciliation

Records before experiment: 2839.

Records after experiment: 2999.

Expected additional records: 160.

Actual additional records: 160.

Every successful response UUID was reconciled
against its database record.

Previous UUID and product identifier mappings
were preserved.

## Pool sizing decision

Retain the existing configuration of five pooled
connections and two overflow connections.

The experiment reached the configured capacity
during warmup without generation failures.

No evidence currently justifies increasing
the connection pool size.

Reevaluate sizing under sustained workloads
and multi-replica deployments.

## Limitations

The experiment instrumented an independent
application service process, not the permanent
HTTP application process.

Repository save duration includes acquisition,
statement execution, commit and release.

Pre-checkout duration includes more than pure
pool acquisition waiting time.

Connection ownership duration is not an exclusive
database transaction execution measurement.

The experiment does not establish optimal pool
sizing, maximum database capacity or multi-replica
production readiness.

## Conclusion

Request-scoped database connection ownership
remained independent of inference under the
tested concurrent workload.

EXP-020 and EXP-021 complete the planned functional
and performance validation of Phase 3.1.

## Evidence

- results/summary.json
- results/connection-ownership.json
- results/database-before.json
- results/database-after.json
