# ADR-014 — Operational Observability Profile

## Status

Accepted for the local laboratory deployment.

## Context

Full OpenTelemetry tracing introduces measurable overhead on
low-latency cached responses.

EXP-034 exceeded the accepted throughput degradation threshold
with 100% trace sampling.

EXP-035 demonstrated acceptable metrics-only performance.
EXP-036 demonstrated acceptable performance with 10% trace sampling.

## Decision

Enable application metrics and configure parent-based
OpenTelemetry trace sampling at 10% for normal operation.

Allow 100% sampling for controlled diagnostic sessions.

Use bounded asynchronous export and an independent TracerProvider
per application instance.

Keep telemetry outside the application readiness dependency chain.

Do not deploy infrastructure images that fail the established
container vulnerability policy.

## Consequences

- Reduced expected trace volume.
- Incomplete trace visibility under probabilistic sampling.
- Diagnostic sampling may introduce additional overhead.
- Cache reuse remains observable through application counters.
- Collector availability is not a readiness requirement.
- Collector outage behavior requires further confirmation.
- Prometheus Server and Grafana deployment remain deferred.
- Cloud telemetry costs and sampling require separate validation.

## Evidence

See experiments/observability/README.md.
