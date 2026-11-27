# PostgreSQL Container Hardening

## Status

Validated in an isolated Local GPU Lab environment.

## Date

2026-11-27

## Objective

Select and harden a PostgreSQL container image without
changing the database engine version or weakening the
platform vulnerability policy.

## Image comparison

| Metric | Debian Trixie | Alpine | Hardened Alpine |
|---|---:|---:|---:|
| Total findings | 445 | 84 | 0 |
| Critical | 2 | 1 | 0 |
| High | 99 | 32 | 0 |
| Medium | 146 | 40 | 0 |
| Low | 164 | 10 | 0 |
| Unknown | 34 | 1 | 0 |
| Blocking findings | 29 | 33 | 0 |
| Security gate | FAIL | FAIL | PASS |

All results were obtained using Trivy on the same
experimental date.

## Base image

PostgreSQL 17.12 on Alpine 3.24.4.

Immutable base image:

postgres@sha256:f9cf3e1f0066f0eb0c48707d864f0ac5941e9ff454a072077d97a4d278d07d73

## Validated candidate image

sha256:38bc685e0dbcfe1021bf37d92cf0a803b19543515992f8c633c5aee5eaf91193

This is the local image ID, not a registry manifest digest.

## Hardening decisions

- Retain the official PostgreSQL entrypoint.
- Update vulnerable Alpine packages.
- Remove gosu from the runtime filesystem.
- Execute directly as UID/GID 70:70.
- Enforce a read-only root filesystem.
- Drop all Linux capabilities.
- Enable no-new-privileges.
- Use dedicated writable temporary filesystems.
- Store database files in an independent volume.
- Require SCRAM-SHA-256 authentication.

## Runtime validation

All validation controls passed:

- Database initialization and readiness.
- Non-root execution.
- Read-only root filesystem.
- Zero effective capabilities.
- No-new-privileges enforcement.
- SCRAM-SHA-256 authentication.
- Invalid password rejection.
- Transaction commit and rollback.
- Graceful shutdown.
- Container recreation.
- Data persistence.

## Experiment incident

The initial transaction validation failed because
docker exec did not forward standard input to psql.

Adding the interactive flag resolved the test harness
failure without changing the PostgreSQL image.

## Reproduction

Run from the repository root:

    docker build --pull=false \
      -f experiments/postgresql-hardening/Dockerfile.alpine \
      -t genai-platform-postgres:17.12-hardened \
      experiments/postgresql-hardening

    ./scripts/security/check-vulnerabilities.sh \
      genai-platform-postgres:17.12-hardened os

    ./experiments/postgresql-hardening/validate-runtime.sh

## Limitations

Zero detected vulnerabilities does not guarantee
the absence of vulnerabilities.

The assessment is limited to the scanner coverage
and vulnerability database used at evaluation time.

Removing gosu from the runtime filesystem does not
remove its bytes from the inherited image layers.

APK repositories are not pinned to immutable snapshots.

Database backup and restoration, restricted application
roles, network integration, TLS and concurrent workloads
require additional validation.

This experiment does not constitute production approval.

## Related architecture

ADR-007: Provider-Independent and Scalable Persistence.
