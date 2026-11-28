# End-to-End PostgreSQL Persistence Integration

## Status

Validated on 2026-11-28 in the Local GPU Lab.

## Objective

Integrate durable PostgreSQL persistence into the
existing model-independent GenAI application without
coupling database connection ownership to inference.

## Validated application image

Source revision:

5c3aba4b248b66b6993305a60d57aff97b162d98

Image ID:

sha256:b72d60b20ad1a94477976301b04b3ca5805ac4ba5b3af7ffffedd70bd9829147

Image size: 182964204 bytes.

Runtime user: 10001:10001.

## Architecture

- FastAPI asynchronous application.
- Independent vLLM inference service.
- PostgreSQL 17.12 hardened container.
- SQLAlchemy asynchronous repository.
- Psycopg 3 binary implementation.
- Dedicated restricted runtime database role.
- File-backed database credentials.
- Independent application and database networks.
- External persistent database volume.

Persistence is configurable without rebuilding
the application image.

When persistence is enabled, successful generation
responses require a confirmed database commit.

## Connection pool

- Pool size: 5.
- Maximum overflow: 2.
- Acquisition timeout: 5 seconds.
- Connection timeout: 5 seconds.
- Statement timeout: 5000 milliseconds.
- Lock timeout: 3000 milliseconds.
- Persistence deadline: 15 seconds.
- Database readiness deadline: 3 seconds.

The engine is owned by the application lifespan.

## End-to-end validation

Real HTTP requests triggered GPU inference and
automatic PostgreSQL persistence.

Validated properties:

- HTTP and database UUID consistency.
- Generated content consistency.
- Model provenance mapping.
- Relational record containing 26 columns.
- Independent generation UUIDs.
- Repeated effective generation fingerprints.
- Unknown verified revisions remain unknown.

## Database outage and recovery

PostgreSQL was stopped in a controlled experiment.

Observed behavior:

- Application liveness remained available.
- Application readiness returned HTTP 503.
- Persistence-disabled generation remained available.
- Persistence-enabled generation returned HTTP 503.
- Error code: PERSISTENCE_UNAVAILABLE.
- Existing record count was preserved.
- New generations succeeded after database recovery.
- No API or inference restart was required.

## Connection ownership experiment

SQLAlchemy checkout and checkin events were recorded
during a real inference and persistence operation.

| Event | Elapsed time (ms) |
|---|---:|
| Inference start | 17.994 |
| Inference end | 374.733 |
| Database checkout | 391.987 |
| Database checkin | 399.004 |
| Generation complete | 399.099 |

Inference duration: 356.739 milliseconds.

Database connection ownership: 7.017 milliseconds.

The experimental pool had no checked-out connections
throughout inference.

Connection ownership duration excludes acquisition
and does not represent total persistence overhead.

This experiment used a single isolated generation.

## Candidate promotion

The candidate application was initially deployed
in parallel using a separate Compose project.

The existing inference and database services were
not restarted during application promotion.

The validated application was promoted to the
primary API endpoint.

An additional application rollback and subsequent
promotion occurred during deployment.

The seven experimental generation records were
verified after the final application deployment.

## Operational configuration

The complete persistent deployment consists of:

- compose.yaml
- compose.postgres.yaml
- compose.persistence.yaml

All three Compose files must be used together for
normal platform deployment and lifecycle operations.

The base Compose file alone represents the historical
deployment without persistence.

Do not remove orphan containers when intentionally
using only a subset of the Compose configuration.

## Quality and security

- 429 automated tests passed.
- 722 application statements covered.
- 170 application branches covered.
- 100% application code coverage.
- 222 container vulnerability findings.
- Zero critical findings.
- Zero policy blockers.

Residual findings require continued assessment.

## Limitations

The initial HTTP samples are functional validation,
not a representative performance benchmark.

Concurrent connection ownership remains to be tested.

An interruption during transaction commit has not
been reproduced against the live database.

Backup restoration, TLS, credential rotation and
distributed migration coordination remain pending.

The deployment has not received production approval.

## Next experiment

EXP-020: Persistence Performance Benchmark.

Compare identical application images with persistence
enabled and disabled under controlled workloads.

## Related decisions

ADR-005: Horizontal scalability.
ADR-006: Model independence.
ADR-007: Provider-independent persistence.
