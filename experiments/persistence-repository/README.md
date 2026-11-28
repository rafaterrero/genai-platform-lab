# Asynchronous PostgreSQL Repository Validation

## Status

Validated on 2026-11-28 in the Local GPU Lab.

## Objective

Validate the SQLAlchemy persistence adapter against
a real PostgreSQL instance independently of FastAPI
and the inference provider.

## Technology

- PostgreSQL 17.12.
- SQLAlchemy 2.0.58.
- Psycopg 3.3.9.
- AsyncAdaptedQueuePool.
- Alembic revision 0001_generations.

## Architecture

SQLAlchemyGenerationRepository implements the
provider-independent GenerationRepository contract.

The repository receives an externally owned
asynchronous SQLAlchemy engine.

The adapter maps immutable GenerationRecord entities
to relational columns and returns successfully only
after transaction commit and connection release.

## Experimental environment

The existing migration validation harness provisions
an isolated PostgreSQL instance with independent
credentials, network and storage.

No permanent database records are modified.

The experiment deliberately uses:

- Pool size: 1.
- Maximum overflow: 0.
- Pool acquisition timeout: 0.5 seconds.

An independent verification engine uses NullPool.

## Results

| Validation | Result |
|---|---|
| Repository health | PASS |
| Async INSERT and COMMIT | PASS |
| Connection release | PASS |
| Relational mapping (26/26) | PASS |
| Independent commit visibility | PASS |
| Duplicate UUID rejection | PASS |
| Connection recovery after failure | PASS |
| Pool exhaustion | PASS |
| No write after pool timeout | PASS |
| Pool recovery | PASS |
| Repeated fingerprint acceptance | PASS |
| Final data integrity | PASS |
| Engine disposal | PASS |
| Migration lifecycle regression | PASS |

## Quality controls

- 375 automated tests passed.
- 647 application statements covered.
- 152 application branches covered.
- 100% application code coverage.

## Failure semantics

Pool exhaustion produces PersistenceTimeoutError.

Database connectivity failures and ambiguous commit
outcomes are represented by domain exceptions.

Failed connection acquisition does not produce a write.

A new operation can succeed after pool recovery.

Automatic transaction retries are not implemented.

## Reproduction

Run from the repository root:

    ./experiments/persistence-migrations/validate-migrations.sh --repository

## Limitations

Ambiguous commit outcomes have only been tested
using unit test simulations.

The pool exhaustion test is deterministic and does
not represent a sustained concurrent production workload.

Application integration, database outage recovery,
end-to-end deadlines and persistence performance
measurements remain pending.

## Related decisions

ADR-005: Horizontal scalability.
ADR-007: Provider-independent persistence.
