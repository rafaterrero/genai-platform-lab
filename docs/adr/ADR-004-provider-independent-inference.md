# ADR-004: Provider-Independent Inference

## Status

Accepted

## Date

2026-11-26

## Context

The application must support different inference
providers without coupling its business logic to
a specific model-serving implementation.

## Decision

Define a provider-independent inference contract
using Python Protocol and immutable dataclasses.

Implement vLLM as the initial inference adapter
using an asynchronous HTTPX client.

## Design Principles

- Dependency inversion.
- Reusable HTTP connection pooling.
- Explicit transport timeouts.
- Upstream response validation.
- Provider-independent exceptions.
- No automatic inference retries.
- Environment-driven configuration.
- Independent unit and live integration tests.

## Validation Evidence

- 24 inference adapter unit tests passed.
- Adapter line and branch coverage: 100%.
- Live provider health check: PASS.
- Real model inference: PASS.
- Observed single-request latency: 668.67 ms.

## Limitations

The latency observation is not an application
overhead benchmark.

The configured model identity is not independently
verified against the loaded model weights.

Transport timeouts do not enforce a global
end-to-end execution deadline.

Upstream authentication is not implemented yet.

## Consequences

Business logic can remain independent of vLLM
when adding managed cloud inference providers.

The application lifecycle must manage the shared
HTTP client and close it during shutdown.
