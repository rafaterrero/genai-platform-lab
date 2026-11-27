# ADR-006: Model Identity and Model Independence

## Status

Accepted

## Date

2026-11-27

## Context

ADR-004 introduced a provider-independent
inference protocol and a vLLM adapter.

The current implementation still contains
model-specific configuration and incomplete
model identity verification.

Persistence and response caching require a
consistent representation of effective generation
identity across providers and deployments.

## Decision

Model independence is a mandatory platform
architecture requirement.

Extend ADR-004 without replacing its existing
dependency inversion principles.

Separate business instructions, inference policy,
provider selection and effective model identity.

## Logical contracts

The platform will distinguish:

- Inference provider.
- Logical model identity.
- Provider-specific model identifier.
- Served model or deployment identifier.
- Model revision, when verifiable.
- Versioned deployment identity.
- Model capabilities.
- Effective generation parameters.
- Provider-specific configuration fingerprint.
- Prompt version and template fingerprint.
- Prompt construction version.
- Effective inference request fingerprint.

Configured identity and upstream-reported identity
must not be treated as equivalent to verified weights.

Unsupported parameters and capabilities must
follow explicit adapter policies.

Provider-specific completion reasons and exceptions
must be translated into normalized domain outcomes.

## Prompt management

Prompt construction must remain independent
of a particular inference provider.

Generation parameters must be governed by
an explicit inference policy.

Provider-specific chat formatting and reasoning
configuration belong in the adapter or model profile.

## Persistence

Generation records must preserve sufficient
provenance to identify the effective model,
provider, prompt and generation configuration.

Provider-specific metadata may be stored separately
without changing the common persistence contract.

Unknown metadata must remain explicitly unknown.

## Cache identity

Response cache keys must incorporate:

- Cache schema version.
- Effective canonical inference request.
- Provider and model identity.
- Model revision or versioned deployment identity.
- Prompt and generation policy versions.
- Effective generation configuration.
- Tenant or authorization scope, where applicable.

The selected inference target must be resolved
before cache lookup.

Fallback results must not be stored under an
incorrect model or deployment identity.

Cached response content must remain separate
from per-request identifiers and delivery metadata.

A cache hit must not be counted as a new
inference operation.

## Validation

- Model switching without business logic changes.
- Provider switching through a shared contract.
- Capability compatibility tests.
- Model identity mismatch detection.
- Provider-independent error normalization.
- Model-aware cache isolation.
- Model and prompt provenance in persisted records.
- Comparative model quality and performance tests.

## Consequences

Model-specific differences are managed explicitly
rather than hidden behind a false universal abstraction.

Dynamic routing and advanced model registries
are deferred until justified.

## Related requirements

MDL-001 through MDL-014.

## Related decisions

- ADR-004: Provider-independent inference.
- ADR-005: Horizontal scalability.
