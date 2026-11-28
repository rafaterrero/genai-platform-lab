# ADR-008 — Multi-Layer Generation Caching

## Status

Proposed.

Date: 2026-11-28.

## Context

The platform has validated asynchronous inference,
model-independent generation identity and durable
PostgreSQL persistence.

EXP-020 and EXP-021 established the uncached
performance and database connection ownership baseline.

Application-level caching must reduce unnecessary
inference without weakening existing correctness,
authorization, provenance or durability guarantees.

This decision extends ADR-005, ADR-006 and ADR-007.

## Decision

Introduce a provider-independent multi-layer
generation cache.

L1 is an optional process-local optimization.

L2 is a future shared Redis implementation.

Neither cache layer is a system of record.

The initial implementation remains disabled by default.

## Pre-inference preparation

Inference adapters must support deterministic
preparation of effective inference requests.

Preparation must:

- Validate model capabilities.
- Resolve the configured inference identity.
- Construct the effective outbound payload.
- Calculate the generation fingerprint.
- Avoid network calls and database acquisition.

The prepared execution plan must be immutable.

Execution must consume the prepared payload without
independently reconstructing its generation parameters.

The existing generate(request) contract remains
available for backward compatibility.

Providers without safe preparation capabilities
must not participate in response caching.

## Canonical cache identity

Reuse the existing generation fingerprint.

The cache key must additionally incorporate:

- Cache schema version.
- Trusted authorization scope.
- Persistence namespace.

The existing generation fingerprint incorporates
the effective inference request, configured model
identity, adapter version and outbound payload.

Model revision and deployment identity must be
sufficient to establish a safe cache namespace.

Unknown or mutable deployment identities must
disable reuse unless an explicit safe deployment
namespace has been established.

Configured revisions must not be presented as
independently verified model revisions.

Fallback providers must use their own effective
identity and cache namespace.

## Initial cache eligibility policy

Cache reuse requires an explicit trusted server-side
authorization of the configured deployment.

Both configured model revision and deployment version
must be present.

Their presence alone does not establish deployment
immutability or independently verified model weights.

The initial conservative policy permits reuse only
for zero-temperature requests with an explicit seed.

This policy does not guarantee deterministic GPU
execution or identical generated outputs.

Missing trusted authorization context disables reuse.

Persistence identity includes both the persistence
mode and an explicit storage namespace.

Different durable databases must not share cached
generation references.

An unavailable cache identity must bypass reuse
without preventing ordinary inference.

## Authorization isolation

Authorization scope must originate from trusted
server-side context.

Client-provided identifiers are not sufficient
to establish authorization.

The initial implementation may use an explicit
single laboratory scope.

This does not constitute validated multi-tenant
authorization or isolation.

Production reuse requires authenticated and
authorized scope resolution.

## Cache entry semantics

Cache entries contain validated generated content
and its original inference provenance.

Entries must not contain reusable HTTP responses
or another consumer's delivery metadata.

A product identifier may be excluded from content
identity only when it does not affect inference
or authorization.

Every response must use the current request's
product identifier.

## Generation and delivery identity

Separate original model generations from
individual deliveries of generated content.

A generation identifies actual model inference.

A delivery identifies one successful content
delivery operation.

A cache hit must not be represented as a new
model inference.

Introduce independent delivery identifiers.

Preserve original generation identifiers and
model provenance when reusing content.

## API compatibility

Preserve the existing V1 generation endpoint
and its uncached response semantics.

Introduce a versioned V2 contract for
cache-aware delivery operations.

The new contract must distinguish:

- Original generation identifier.
- Independent delivery identifier.
- Current product identifier.
- Cache outcome.
- Newly consumed inference tokens.
- Current delivery latency.
- Original generation provenance.

Cache hits consume zero new inference tokens.

Original token usage may remain available as
separately identified provenance metadata.

## Durable persistence

When persistence is enabled:

- Original generations must be committed.
- Every successful V2 delivery must be committed.
- Cached generations must reference committed state.
- Cache publication must follow confirmed
  generation persistence.
- A failed delivery write must prevent HTTP success.

Introduce a generation_deliveries relation with
a foreign key to the original generation.

The historical generations relation must remain
compatible with existing records and V1 operations.

Original generations may exist without a confirmed
delivery if delivery persistence subsequently fails.

Do not fabricate historical delivery records.

Do not publish cache entries after an ambiguous
original generation commit outcome.

No automatic transaction retries or exactly-once
delivery guarantees are introduced by this decision.

Persistence-enabled and persistence-disabled cache
entries must not be shared.

A future distributed cache must also isolate
independent durable database namespaces.

## Delivery domain invariants

V2 delivery identifiers must be independent
of original generation identifiers.

Multiple deliveries may reference the same
original generation.

Each delivery must retain the current product
identifier rather than the original product identity.

Delivery cache outcomes are defined independently
from the historical V1 cache status contract.

Supported V2 outcomes:

- DISABLED.
- MISS.
- L1_HIT.
- L2_HIT.
- COALESCED.

COALESCED identifies a consumer that joined an
existing in-flight generation operation.

Coalesced deliveries must not be reported as
ordinary cache hits or additional model inference.

Actual inference counts must be derived from
original generation and provider telemetry,
not delivery cache status alone.

Delivery records store pre-persistence latency.

This duration excludes the delivery record's own
persistence operation and HTTP response transmission.

End-to-end delivery latency must be measured
independently.

Original inference token usage remains associated
with the original generation.

Delivery timestamps must be timezone-aware
and normalized to UTC.

The delivery persistence contract must return only
after confirmed transaction commit and resource release.

The initial laboratory scope does not implement
authenticated multi-tenant delivery authorization.

## L1 implementation

Use an in-process bounded cache with:

- Least recently used eviction.
- Monotonic expiration.
- Maximum entry count.
- Estimated memory budget.
- Configurable expiration duration.

Initial proposed defaults:

- Enabled: false.
- Maximum entries: 10000.
- Estimated memory budget: 64 MiB.
- TTL: 300 seconds.

Estimated entry size is not a hard process RSS limit.

Oversized entries must not be admitted.

Cache reads must not extend the configured lifetime.

Expired entries must not be returned.

## Local cache implementation details

The cache storage contract is asynchronous to support
both process-local and future distributed adapters.

CachedGeneration retains the original generation
identifier and normalized inference result.

It does not contain product or delivery identifiers.

Only completed and valid inference results
are eligible for admission.

The application remains responsible for confirming
durable generation persistence before cache publication.

The local adapter maintains separate LRU and expiration
indexes using a fixed monotonic TTL.

Reads update recency but do not renew expiration.

Accepted replacements establish a new expiration.

Expired entries are removed before capacity eviction.

Oversized entries are rejected without evicting
other entries or replacing an existing valid entry.

Estimated memory accounting uses serialized UTF-8
content plus a fixed per-entry overhead allowance.

This accounting does not establish a hard bound
on Python heap usage or process RSS.

Local operations do not suspend and are confined
to their owning application event loop.

The local cache is not a cross-thread or
cross-process synchronization mechanism.

Counters distinguish hits, misses, evictions,
expirations and rejected admissions.

Single-flight coordination remains independent
of the storage adapter.

## Concurrent access

Implement process-local single-flight coordination
for equivalent cache misses.

Concurrent requests for the same cache identity
should share one original inference operation.

Each consumer retains independent delivery identity
and persistence semantics.

The implementation must define:

- Bounded in-flight coordination.
- Producer execution deadlines.
- Independent consumer cancellation.
- Producer failure propagation.
- Cleanup of completed and failed work.
- Graceful application shutdown.

Never hold a database connection while waiting
for inference or single-flight completion.

Process-local single-flight does not provide
cross-replica coordination.

## Local single-flight implementation

The coordinator is independent of cache storage.

Initial proposed limits:

- 64 simultaneous producer keys.
- 128 consumers per key, including the first consumer.
- 95-second cooperative producer deadline.

Admission and task registration do not suspend.

Consumer cancellation must not cancel a shared
producer or other consumers.

A producer may complete after all consumers
have cancelled, subject to its execution deadline.

Completed producer tasks are collected and removed.
Unobserved task failures must be retrieved.

Capacity exhaustion causes an explicit rejection.

Do not bypass admission limits by starting
additional uncoordinated inference operations.

Application shutdown must close the coordinator
before disposing inference and database resources.

The producer must include validated generation
and confirmed original persistence where required.

Cache publication must precede successful
producer completion when admission succeeds.

Each consumer persists its own delivery independently.

Recheck cache availability inside the producer when
integrating asynchronous distributed cache lookups.

The first consumer may cancel before delivery.
Therefore, delivery status alone cannot establish
the number of actual inference operations.

The coordinator is confined to one application
event loop and provides no cross-replica guarantee.

Execution deadlines and shutdown rely on
cooperative cancellation by the underlying adapters.

## Cache failure policy

The cache is an optimization.

Cache infrastructure failures must permit a safe
fallback to normal generation when appropriate.

Authorization and persistence failures must not
be silently bypassed.

Do not cache:

- Incomplete generations.
- Invalid generated content.
- Failed inference operations.
- Unconfirmed durable generations when persistence
  is required.

## V2 application integration

The V2 endpoint is explicitly enabled through configuration.
V1 remains uncached and preserves its existing response contract.

L1 caching and deployment reuse authorization are disabled
by default. Reuse requires an explicit trusted laboratory
scope and persistence namespace.

The V2 service requires valid original generation provenance
and a generation fingerprint. Providers without preparation
support may generate without cache reuse.

Cache entries are checked against the prepared fingerprint,
configured model identity and output word limit.

Cache dependency unavailability permits normal generation.
Persistence failures do not permit successful responses.

Original generation persistence precedes cache publication.
Each consumer confirms its own independent delivery record.

A failed delivery may leave a committed original generation
available for subsequent requests.

Cache hits and coalesced consumers report zero newly consumed
inference tokens. Original usage remains separately available.

Cache storage counters count storage accesses, including
the producer's second lookup, rather than HTTP requests.

The single-flight coordinator is closed before disposing
the cache, inference HTTP client and database engine.

The shared producer deadline is derived from the configured
generation and original persistence deadlines plus five seconds.

V2 readiness includes delivery repository read access when
persistence is enabled.

Live GPU validation and performance measurements remain
required before promotion.

## Future Redis L2

L2 must use the same canonical cache identity.

Redis entries must use versioned serialization
and bounded expiration.

L1 promotion must respect the remaining
lifetime of the L2 entry.

Distributed coordination, invalidation and
cross-replica reuse require independent validation.

Redis availability must not become a mandatory
dependency for durable generation.

## Observability

Distinguish:

- L1 hits and misses.
- L2 hits and misses.
- Single-flight joins.
- Actual inference operations.
- Cache evictions and expirations.
- Original generation persistence.
- Delivery persistence.
- Cache infrastructure failures.

Do not report reused inference tokens as new
model consumption.

## Security

Do not log raw prompts, credentials or sensitive
cache contents.

Use trusted authorization namespaces.

A hash is not an authorization mechanism.

Cache entries must remain subject to the same
content and security policy as original generations.

## Validation

Required before L1 promotion:

- Exact cache identity determinism.
- Model and deployment isolation.
- Authorization namespace isolation.
- Persistence namespace isolation.
- TTL and LRU correctness.
- Bounded cache capacity.
- Concurrent miss coalescing.
- Failure and cancellation recovery.
- Original provenance preservation.
- Independent delivery identifiers.
- Exact database reconciliation.
- Unchanged V1 behavior.
- Real GPU inference counter reconciliation.
- Performance comparison against EXP-020.

## Consequences

The application avoids redundant inference while
retaining explicit durable state and delivery identity.

The persistence schema requires an additive migration.

A cache-aware API contract requires versioning.

Additional coordination and observability complexity
must be tested rather than assumed correct.

## Out of scope

- Semantic similarity caching.
- Cross-tenant content sharing.
- Distributed exactly-once inference.
- Redis implementation during the initial L1 phase.
- Production capacity certification.
- Azure deployment.

## Phase 3.2 validation outcome

The process-local implementation has passed functional,
performance, persistence failure and promotion validation.

EXP-023 demonstrated one inference for sixteen equivalent
concurrent requests.

EXP-024 demonstrated 73.05x and 27.06x repeated-workload
throughput improvements at concurrency 1 and 16.

The C16 P95 reduction of 89.77% is an explicitly accepted
deviation from the 90% target.

No material unique-workload regression was observed.

The permanent API now exposes V1 and cache-aware V2.

See [L1 validation evidence](../../experiments/l1-cache/README.md).

ADR-008 remains Proposed pending distributed L2 implementation
and multi-replica validation.

## Phase 3.3 validation outcome

Optional Redis L2 caching is implemented and promoted.

Cross-replica reuse, remaining TTL promotion and
dependency failure recovery have been validated.

The initial concurrency benchmark exposed unnecessary
inference operations under Redis connection contention.

Bounded asynchronous connection acquisition resolved
the observed benchmark deviation without increasing
the connection limit.

The corrected experiment completed 291 requests with
98 inference operations and no unexpected cache misses.

See [L2 validation evidence](../../experiments/l2-cache/README.md).

ADR-008 remains Proposed pending distributed producer
coordination and horizontal scaling validation.

## Phase 3.4 validation outcome

Distributed best-effort producer coordination is implemented,
validated and promoted in the Local GPU Lab.

EXP-027 completed 112 equivalent requests with three
actual inference operations across one to four replicas.

EXP-028 validated bounded contention, synthetic orphaned
lease recovery and unique-workload scaling.

API scaling alone did not materially improve unique-workload
throughput with the shared inference backend.

Exactly-once inference is not guaranteed.

Cloud compatibility of conditional Redis commands remains
an explicit deployment requirement.

See [distributed validation evidence](../../experiments/distributed-single-flight/README.md).
