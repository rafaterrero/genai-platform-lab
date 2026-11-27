# ADR-005: Horizontal Scalability and Stateless Design

## Status

Accepted

## Date

2026-11-27

## Context

The initial platform runs one application container
and one GPU inference container.

EXP-018 established an application performance
baseline under concurrent closed-loop workloads.

Concurrent request processing does not establish
horizontal scalability across application replicas.

## Decision

Design application and inference components
for independent horizontal scaling.

Application replicas will not depend on authoritative
process-local or container-local durable state.

PostgreSQL will provide shared durable persistence.

Redis will provide shared response caching.

Process-local L1 caching will remain disposable
and non-authoritative.

## Implementation principles

- Stateless application replicas.
- No required session affinity.
- Globally unique generation identifiers.
- Explicit transaction boundaries.
- Bounded connection pools and concurrency.
- Resource budgets across all replicas.
- Distributed coordination where required.
- Separate liveness and readiness checks.
- Graceful resource lifecycle management.
- Explicit overload and dependency failure policies.
- Independent application and inference scaling.

Database migrations must be coordinated deployment
operations, not uncontrolled startup tasks
executed by every application replica.

Inference calls must not hold database transactions
or checked-out database connections unnecessarily.

Distributed caching must address cache stampedes,
expiration, model identity and invalidation.

Retries and duplicate requests must have explicit
semantics. Exactly-once execution is not assumed.

## Scaling strategy

Application scaling candidates:

- Concurrent HTTP requests.
- Request throughput.
- CPU and memory consumption.
- Response latency.

Inference scaling candidates:

- Waiting requests.
- Active sequences.
- Time to first token.
- Request latency.
- Effective inference throughput.

GPU utilization alone is insufficient to establish
inference capacity or scaling efficiency.

## Validation

- Application deployment with one, two and four replicas.
- Shared database operations across replicas.
- Cross-replica cache reuse.
- Bounded resource consumption under overload.
- Controlled replica failure and recovery.
- Independent inference scaling.
- Graceful shutdown and progressive deployment.

## Consequences

Shared services introduce additional failure modes,
operational dependencies and resource constraints.

Distributed coordination will be introduced only
where justified by correctness or measured demand.

The local single-GPU deployment remains the
initial development and benchmarking environment.

## Related requirements

SCL-001 through SCL-012.

## Related decisions

- ADR-001: Local-first development.
- ADR-004: Provider-independent inference.
- ADR-006: Model identity and model independence.
