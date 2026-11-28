# PostgreSQL Deployment and Access Control

## Status

Validated in the Local GPU Lab on 2026-11-28.

## Infrastructure

- PostgreSQL 17.12 on hardened Alpine.
- Dedicated internal Docker network.
- No published database ports.
- External persistent Docker volume.
- Non-root execution as UID/GID 70:70.
- Read-only root filesystem.
- All Linux capabilities dropped.
- No-new-privileges enabled.
- SCRAM-SHA-256 authentication.
- Credentials stored outside the Git repository.

## Database roles

| Role | Responsibility | Connection limit |
|---|---|---:|
| lab_admin | Database administration | Unlimited by role |
| genai_migrator | Schema ownership and migrations | 3 |
| genai_runtime | Restricted application access | 40 |

The server has a configured maximum of 100 connections.

## Authorization

The genai schema is owned by genai_migrator.

The runtime role has schema USAGE but not CREATE.

Neither application nor migration roles have superuser,
database creation, role creation, replication or
row-level security bypass privileges.

Temporary table creation is restricted.

Table-level permissions will be granted explicitly
through versioned Alembic migrations.

The runtime role must not modify migration metadata.

## Bootstrap

The bootstrap-roles.sql script initializes the roles,
schema ownership and database privileges.

Passwords must be supplied securely through psql
variables without committing credential values.

The bootstrap is transactional and intended for
initial provisioning, not repeated execution or
credential rotation.

## Validation results

- Authenticated administrative connection: PASS.
- Migration role authentication: PASS.
- Runtime role authentication: PASS.
- Private network connectivity: PASS.
- Migration role DDL authorization: PASS.
- Runtime role DDL rejection: PASS.
- Expected SQLSTATE for denied DDL: 42501.
- Transaction rollback: PASS.
- Existing application smoke test: PASS.

## Scalability

Proposed initial SQLAlchemy pool configuration:

- Pool size: 5.
- Maximum overflow: 2.
- One worker per application replica.

Four replicas would require up to 28 application
connections, within the runtime role limit of 40.

The connection pool configuration remains pending
implementation and performance validation.

## Limitations

Application persistence is not yet implemented.

Table-level DML permissions, TLS, backup restoration,
credential rotation and concurrent workloads require
additional validation.

Docker Compose file-backed secrets are not equivalent
to a managed production secret store.

## Related architecture

ADR-005: Horizontal scalability.
ADR-007: Provider-independent persistence.
