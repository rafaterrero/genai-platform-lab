# PostgreSQL Schema Migration Validation

## Status

Validated on 2026-11-28 in the Local GPU Lab.

## Technology

- PostgreSQL 17.12.
- SQLAlchemy 2.0.58.
- Psycopg 3.3.9.
- Alembic 1.20.1.

## Schema

Initial revision: 0001_generations.

Table: genai.generations.

- 26 columns.
- 11 check constraints.
- UUID primary key.
- Non-unique generation fingerprint index.
- Timezone-aware creation timestamp.
- Explicit model provenance metadata.
- Typed generation parameters.
- No raw prompt or original request payload.

## Migration architecture

Migrations execute independently of application startup.

The migration process uses a dedicated database role
and a synchronous SQLAlchemy engine with NullPool.

The runtime role cannot alter the schema or migration
metadata.

## Experimental validation

An isolated PostgreSQL instance was initialized using
independent credentials, network and persistent volume.

Results:

- Offline upgrade and downgrade SQL: PASS.
- Live upgrade: PASS.
- Schema drift check: PASS.
- Runtime INSERT and SELECT: PASS.
- Duplicate fingerprint acceptance: PASS.
- Duplicate UUID rejection: PASS.
- Invalid fingerprint rejection: PASS.
- Incomplete revision evidence rejection: PASS.
- Unauthorized UPDATE and DELETE rejection: PASS.
- Unauthorized DDL rejection: PASS.
- Alembic metadata access rejection: PASS.
- Data integrity preservation: PASS.
- Live downgrade and re-upgrade: PASS.

## Permanent deployment

The initial migration was applied independently of
the existing API and inference containers.

A pre-migration database archive was generated and
its archive structure was checked.

## Limitations

Alembic drift checks do not establish exhaustive
equivalence of all database constraints and grants.

Downgrading the initial revision destroys generation
records. It is not a data restoration mechanism.

Database backup restoration remains unvalidated.

Local migration locking does not provide distributed
deployment coordination.

Application persistence and concurrent workload
validation remain pending.

## Related decisions

ADR-005: Horizontal scalability.
ADR-007: Provider-independent persistence.
