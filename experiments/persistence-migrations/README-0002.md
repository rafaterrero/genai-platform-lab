# EXP-022 — Database Recovery and Additive Delivery Migration

## Status

PASS — 2026-11-28, Local GPU Lab.

## Objective

Validate logical database recovery and introduce durable
generation delivery storage without breaking the existing
application or modifying historical generation records.

## Backup and restoration

A PostgreSQL custom-format logical backup was created
and verified using SHA-256.

The archive was restored into an isolated PostgreSQL
container using an independent data volume.

All 2999 historical generation records were restored.

The complete contents of all generation columns were
compared using deterministic ordered serialization
and SHA-256 fingerprints.

Schema definitions and Alembic revisions matched.

Production credentials were not copied into the
disposable recovery environment.

## Additive schema migration

Revision: 0002_generation_deliveries.

Previous revision: 0001_generations.

The migration adds a separate generation_deliveries
relation without altering the existing generations table.

The new relation contains:

- delivery_id.
- generation_id.
- product_id.
- cache_status.
- pre_persistence_latency_ms.
- created_at.

A foreign key references the original generation.

Referenced generations cannot be deleted while
associated delivery records exist.

The runtime role receives SELECT and INSERT permissions.

## Integrity validation

Validated against real PostgreSQL:

- Independent generation and delivery identifiers.
- Multiple deliveries referencing one generation.
- All five supported delivery outcomes.
- Primary key uniqueness.
- Foreign key integrity.
- Required column constraints.
- Product identifier validation.
- Finite and nonnegative latency.
- Finite timestamps.
- Restricted runtime database permissions.
- Protection against deletion of referenced generations.

## Historical application compatibility

The historical application image 5c3aba4 was deployed
against an isolated restored database upgraded to 0002.

A real V1 HTTP request triggered GPU inference and
successfully persisted the generated content.

V1 did not create an artificial delivery record.

The existing API contract remained operational.

## Migration lifecycle

| Stage | Generations | Deliveries |
|---|---:|---:|
| Restored 0001 | 2999 | Not present |
| Upgrade 0002 | 2999 | 0 |
| Integrity validation | 2999 | 5 |
| Historical V1 generation | 3000 | 5 |
| Downgrade 0001 | 3000 | Not present |
| Re-upgrade 0002 | 3000 | 0 |

All operations in this table occurred exclusively
in the disposable database environment.

Original generation content was preserved throughout
the migration lifecycle.

The fresh installation migration chain was also
validated using the disposable database validator.

## Permanent deployment

The permanent database was upgraded to revision
0002_generation_deliveries.

Results:

- 2999 historical generations preserved.
- Zero initial delivery records.
- Original generation schema unchanged.
- Complete generation data fingerprints unchanged.
- Alembic schema comparison passed.
- Runtime delivery permissions validated.
- Permanent containers unchanged.
- Historical FastAPI readiness remained available.

The permanent application image remains 5c3aba4.

## Rollback strategy

Application rollback and database rollback are separate
operational decisions.

The additive migration preserves compatibility with
the historical V1 application.

A database downgrade destroys delivery records and
must not be used as an automatic application rollback.

## Security and quality

- 559 automated tests passed.
- 844 application statements covered.
- 206 application branches covered.
- 100% application code coverage.
- Secret detection and privacy validation passed.

## Limitations

The validated backup remains local to the laboratory.

Off-site recovery, point-in-time recovery, measured
RPO and RTO, and complete credential recovery remain
outside the scope of this validation.

The backup and permanent migration were executed
using controlled operational shell commands.

The isolated migration validator is versioned.

The local migration lock is not distributed coordination.

V2 application behavior remains unimplemented.

No production readiness certification is claimed.

## Evidence

- results/0002/summary.json
- results/0002/isolated-migration-validation.txt
- results/0002/permanent-migration-validation.txt
- results/0002/fresh-install-validation.txt

The original database archive is intentionally
excluded from the repository.

## Conclusion

The database schema can evolve additively while
preserving historical content and compatibility
with the existing application binary.

The new delivery relation establishes the persistence
foundation required by ADR-008.
