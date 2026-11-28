# Phase 4 — Observability and Performance Validation

## Objective

Validate production-oriented application observability without
compromising generation performance, privacy or service availability.

## Experiment results

| Experiment | Description | Result |
|---|---|---|
| EXP-030 | Application, PostgreSQL and vLLM metric reconciliation | PASS |
| EXP-031 | OTLP HTTP transport | PASS |
| EXP-032 | Distributed trace collection | PASS — observed spans |
| EXP-033 | Collector outage isolation | Unconfirmed |
| EXP-034 | Full instrumentation overhead | FAIL |
| EXP-035 | Metrics-only overhead | PASS |
| EXP-036 | Sampled instrumentation overhead | PASS |

## Metric reconciliation

Four HTTP requests produced three successful responses, two provider
inferences and two V2 deliveries. Application token counters matched
vLLM counters. Existing database records were preserved.

## Distributed tracing

Three requests produced 24 spans across three independent traces.

| Cache status | Spans | Inferences | Deliveries |
|---|---:|---:|---:|
| MISS | 13 | 1 | 1 |
| L1_HIT | 4 | 0 | 1 |
| L2_HIT | 7 | 0 | 1 |

The exported spans demonstrate the operations avoided by cache reuse.
Automated parent-reference validation was not confirmed.

## Performance

ABBA comparisons at concurrency 16.

| Experiment | Path | Throughput loss | P95 increase |
|---|---|---:|---:|
| EXP-034 | MISS | 0.514% | -0.525% |
| EXP-034 | L1_HIT | 14.149% | 2.623% |
| EXP-035 | L1_HIT | -8.507% | -34.997% |
| EXP-036 | L1_HIT | 1.675% | -11.408% |

Acceptance thresholds:

- Maximum throughput degradation: 5%.
- Maximum P95 increase: 10%.

Full tracing failed the L1 throughput requirement.
Metrics-only and 10% trace sampling passed.

Negative degradation values represent observed differences,
not demonstrated causal performance improvements.

The comparisons do not establish statistical significance.
Prometheus scraping overhead was not included.

## Operational profile

- Prometheus application metrics enabled.
- OpenTelemetry parent-based trace sampling at 10%.
- OTLP HTTP transport to a private Collector.
- Bounded asynchronous span export queue.
- Basic diagnostic Collector exporter.
- No prompt, response or product identifiers in span attributes.
- Independent metrics and tracing configuration.
- Persistent generation and delivery storage.
- L1 and L2 caching with distributed coordination.

The permanent API passed MISS and L1_HIT smoke tests,
including generation and delivery identity checks.

## Security validation

- Application: 838 tests passed.
- Statement coverage: 1743/1743.
- Branch coverage: 414/414.
- Secret detection: PASS.
- Repository privacy validation: PASS.
- API image: 222 findings, zero blocking findings.
- Residual API HIGH findings: 53 without available fixes.
- Collector: 1095 Go packages identified, zero detected findings.

The Go security profile requires explicit binary targets and
non-empty dependency inventories. Image filesystem inspection
remains a separate validation requirement.

## Deferred components

| Component | Status |
|---|---|
| Prometheus 3.16.0 | Blocked: 2 fixable HIGH findings |
| Grafana 13.3.2 | Blocked: 15 fixable HIGH findings |
| Ollama 0.40.19 | Blocked: 1 fixable HIGH finding |
| Alert evaluation and delivery | Not validated |
| Durable trace storage | Not implemented |
| Collector outage isolation | Result not confirmed |
| Additional dependency and GPU metrics | Pending |

Prometheus and Ollama share a blocking golang.org/x/net
vulnerability identified as CVE-2026-78661.

Provider independence remains partially validated. Model switching
was demonstrated previously, but real Ollama provider switching
has not been demonstrated.

## Deployment and rollback

Permanent API operations must include these Compose files:

- compose.yaml
- compose.postgres.yaml
- compose.persistence.yaml
- compose.observability-api.yaml

The Collector is managed separately by compose.telemetry.yaml.

Rollback removes the observability API overlay and recreates
only the API service using the previous persistence configuration.

## Limitations

This is a laboratory deployment, not production certification.

OTLP authentication and TLS, durable trace retention, alerting,
long-duration outage testing, residual vulnerability assessment
and cloud cost validation remain outstanding.

Raw experimental measurements and security reports are retained
outside the public repository.

Phase 4 local development is closed with documented limitations.
Azure expenditure before Phase 5: EUR 0.
