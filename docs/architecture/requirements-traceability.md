# Architecture Requirements Traceability

Last review: 2026-11-27
Reviewed baseline: 5ff7f13

## Status definitions

- Partial: implementation or limited evidence exists.
- Planned: implementation or validation is pending.
- Verified: defined acceptance criteria have been met.

## Horizontal scalability

| Requirement | Status | Current evidence or target |
|---|---|---|
| SCL-001 | Partial | Stateless generation service; replica tests pending |
| SCL-002 | Partial | Independent Compose services; scaling tests pending |
| SCL-003 | Planned | PostgreSQL integration |
| SCL-004 | Planned | Redis integration |
| SCL-005 | Partial | Stateless REST interface; distributed validation pending |
| SCL-006 | Partial | Bounded HTTP connection pool |
| SCL-007 | Planned | Explicit overload control |
| SCL-008 | Partial | EXP-017 inference failure and recovery |
| SCL-009 | Planned | Distributed coordination |
| SCL-010 | Partial | vLLM metrics and EXP-018 |
| SCL-011 | Partial | Application resource lifecycle |
| SCL-012 | Partial | UUID identifiers and deterministic model and policy fingerprints |

## Model independence

| Requirement | Status | Current evidence or target |
|---|---|---|
| MDL-001 | Partial | GenerationService dependency inversion |
| MDL-002 | Partial | Common REST schemas and normalized errors |
| MDL-003 | Partial | InferenceProvider protocol and one live adapter |
| MDL-004 | Partial | External model profiles and configuration-driven provider factory |
| MDL-005 | Partial | Per-response serving alias validation; model revision verification pending |
| MDL-006 | Partial | Immutable versioned GenerationPolicy with deterministic fingerprint |
| MDL-007 | Partial | ModelCapabilities and pre-inference compatibility validation |
| MDL-008 | Partial | Deterministic effective generation fingerprint; authorization scope and cache integration pending |
| MDL-009 | Planned | Provider-independent persistence |
| MDL-010 | Partial | Normalized exceptions and completion outcomes; second provider validation pending |
| MDL-011 | Partial | Independent prompt and generation policy versioning |
| MDL-012 | Partial | Preliminary model performance experiments |
| MDL-013 | Partial | Provider abstraction; controlled switching pending |
| MDL-014 | Partial | ModelProvenance integrated with inference results; durable persistence and revision verification pending |

## Evidence

- ADR-004: Provider-independent inference.
- EXP-016: Containerized deployment.
- EXP-017: Inference failure and recovery.
- EXP-018: Application performance baseline.

## Verification policy

A requirement becomes Verified only after its
acceptance criteria are supported by reviewed
implementation and experimental evidence.

Partial evidence must not be presented as complete
architectural validation.
