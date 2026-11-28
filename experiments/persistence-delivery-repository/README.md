# Asynchronous Generation Delivery Repository

## Status

PASS — 2026-11-28, Local GPU Lab.

## Objective

Implement durable delivery persistence without duplicating
transaction management or weakening the existing generation
repository guarantees.

## Architecture

Both SQLAlchemy repositories use common infrastructure
functions for transaction execution and connectivity checks.

The domain repository contracts remain independent.

Both adapters can share an externally owned AsyncEngine.

Transaction execution follows this sequence:

1. Acquire a database connection.
2. Execute the INSERT statement.
3. Confirm the transaction commit.
4. Release the database connection.
5. Return successfully.

No automatic transaction retries are introduced.

## Delivery mapping

All six relational columns are mapped explicitly:

- delivery_id
- generation_id
- product_id
- cache_status
- pre_persistence_latency_ms
- created_at

Multiple deliveries may reference one original generation.

## Automated validation

- 572 automated tests passed.
- 860 application statements covered.
- 206 application branches covered.
- 100% application code coverage.

The new repository tests validate mapping, transaction
ordering, cancellation, health checks and error normalization.

The existing generation repository regression tests passed.

## Live PostgreSQL validation

The experiment used a disposable PostgreSQL 17.12
database with Alembic revision 0002_generation_deliveries.

Updated repository source was mounted into an existing
application dependency image.

The permanent application image was not rebuilt.

Both generation and delivery repository experiments
completed successfully.

The delivery experiment used:

- Pool size: 1.
- Maximum overflow: 0.
- Acquisition timeout: 500 milliseconds.
- Independent observer connections.

All five delivery outcomes were persisted successfully.

Independent connections confirmed the committed values
of all six delivery columns.

Duplicate delivery identifiers and unknown generation
references were rejected.

The pool recovered after failed INSERT operations.

## Pool exhaustion and recovery

The experimental connection was intentionally occupied.

An additional save operation reached the configured
pool acquisition timeout.

No record was created by the failed operation.

After releasing the occupied connection, an explicit
new save operation succeeded.

Six delivery records were confirmed in total.

Previously committed delivery records were preserved.

The original generation count remained unchanged
during the delivery experiment.

Both repositories passed their final health checks.

All experimental engine resources were disposed.

## Migration regression

The complete migration chain remained operational.

Upgrade, downgrade and re-upgrade validation passed
against the disposable database.

No schema drift was detected after re-upgrade.

## Permanent deployment

The permanent API, inference and database containers
retained their identities and start timestamps.

The permanent API readiness endpoint returned success.

The delivery repository is not yet integrated into
the permanent FastAPI application.

## Limitations

Ambiguous commit and post-commit cleanup failure
are covered by simulated error tests.

A real interruption during transaction commit
remains untested.

The pool exhaustion test does not establish
production throughput or optimal pool capacity.

Repository health checks validate connectivity
and read access, not write availability.

The experimental delivery records are not retained
in the permanent database.

## Evidence

- results/validation.txt

Validation commands:

    bash experiments/persistence-migrations/validate-migrations.sh --delivery-repository

This command creates a disposable database environment.

## Next phase

Implement a bounded process-local generation cache.

Preserve original generation identity, provenance
and independent durable delivery semantics.
