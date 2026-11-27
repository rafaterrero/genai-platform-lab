# ADR-007: Provider-Independent and Scalable Persistence

## Status

Accepted

## Date

2026-11-27

## Context

The platform currently performs stateless generation.

EXP-018 established an application performance baseline.

EXP-019 validated model switching through external
configuration and deterministic generation identity.

Persistence must preserve model independence and
support horizontal application scaling.

## Decision

Use PostgreSQL as the shared durable generation store.

Use SQLAlchemy asynchronous database access,
Psycopg 3 and Alembic migrations.

Define persistence through a domain repository protocol.

Business logic must not depend on database-specific
implementations.

## Persistence model

Persist successful validated generations with:

- Globally unique generation identifiers.
- Product identifiers and generated content.
- Effective generation fingerprints.
- Configured and reported model identity.
- Model revision and verification evidence when available.
- Deployment identity.
- Prompt and generation policy metadata.
- Generation parameters, token usage and latency.
- Timezone-aware creation timestamps.

Generation fingerprints must not be unique.

Configured identity must remain distinct from
independently verified model provenance.

Unknown metadata must remain explicitly unknown.

## Transaction policy

Database transactions must not remain open during
inference operations.

Database connections must not be checked out while
waiting for inference.

When persistence is enabled, successful HTTP responses
require successful generation and database commit.

Persistence failures must produce normalized errors.

Ambiguous commit outcomes and duplicate requests must
not be represented as exactly-once execution.

Automatic inference retries remain disabled.

## Horizontal scalability

Application replicas share durable PostgreSQL state.

Connection pools must have explicit limits and timeouts.

Connection budgets must account for all replicas,
workers and additional database consumers.

Database migrations must run as coordinated
deployment operations rather than per-replica
application startup tasks.

## Security and privacy

Database credentials must not be committed to Git.

The application must use a restricted runtime role.

Schema migrations must use a separate privileged role.

The database must not expose a public host port
in the local deployment.

Raw prompts and original request payloads are not
persisted by default.

Data retention and authorization policies must be
defined before production use.

## Benchmarking

Persistence must support explicit enablement and
disablement for controlled performance experiments.

When enabled, persistence failures must not silently
disable durability guarantees.

Measure HTTP latency, throughput, database transaction
latency, pool behavior and inference activity.

Preserve the historical uncached baseline.

## Future caching

PostgreSQL is the authoritative generation store.

L1 and Redis L2 caches must not replace durable state.

Cached response content must remain distinct from
individual request and delivery metadata.

Cache identity must account for effective inference
identity and authorization scope.

## Validation

- Repository unit tests.
- PostgreSQL integration tests.
- Alembic migration validation.
- Transaction commit and rollback tests.
- Database outage and recovery tests.
- Persistence across container recreation.
- Shared persistence across application replicas.
- Performance comparison with persistence disabled.

## Related decisions

- ADR-004: Provider-independent inference.
- ADR-005: Horizontal scalability.
- ADR-006: Model identity and model independence.

## Related requirements

SCL-001, SCL-003, SCL-005, SCL-006,
SCL-008, SCL-009, SCL-012.

MDL-005, MDL-008, MDL-009, MDL-014.
