# GenAI Platform Engineering Lab

> **Build for capabilities, not vendors.**
>
> **Deploy anywhere. Depend only on explicit contracts.**

![Python](https://img.shields.io/badge/Python-3.12-blue)
![Tests](https://img.shields.io/badge/tests-885%20passed-brightgreen)
![Coverage](https://img.shields.io/badge/application%20coverage-100%25-brightgreen)
![Inference providers](https://img.shields.io/badge/inference%20providers-2-blue)
![License](https://img.shields.io/badge/license-Apache--2.0-blue)

An independent, production-oriented engineering laboratory
for designing, implementing, securing, observing and
benchmarking generative AI platforms.

## Engineering Philosophy

A customer's preferred cloud provider may define a
legitimate deployment constraint.

It should not automatically become a foundational
architectural dependency.

This laboratory investigates the distinction between
application portability, infrastructure portability
and operational portability.

The objective is to build for required capabilities,
using explicit contracts and replaceable implementations.

## Business Use Case

Generate multilingual retail and e-commerce product
descriptions from structured product attributes.

The laboratory uses synthetic product information.
No real customer data is required.

## V1 — Functional Foundation

V1 established the application architecture and validated
its principal engineering capabilities.

| Indicator | Result |
|---|---:|
| Engineering commits at reference checkpoint | 46 |
| Automated application tests | 885 |
| Statement coverage | 1891/1891 |
| Branch coverage | 448/448 |
| Real inference providers validated | 2 |
| REST contract versions validated | 2 |
| Validated application revision | 60b4b68 |

These results describe the V1 experimental checkpoint,
not a production certification.

## Architecture

    Client
      |
    FastAPI REST API (V1 / V2)
      |
    Application and domain services
      |
      +-- Inference provider abstraction
      |     +-- vLLM
      |     +-- Microsoft Foundry
      |     +-- Ollama (offline validation only)
      |
      +-- In-process L1 cache
      +-- Redis L2 cache
      +-- Distributed request coordination
      +-- PostgreSQL persistence
      +-- Prometheus-compatible metrics
      +-- OpenTelemetry tracing

Provider-specific inference behavior is encapsulated
behind application interfaces.

Original generations and subsequent deliveries have
separate identities.

Generation fingerprints account for effective inference
configuration and determine eligibility for result reuse.

## Implemented Technology Stack

| Capability | Technology |
|---|---|
| Application | Python, FastAPI, Pydantic |
| Container delivery | Docker, Docker Compose |
| Local inference | NVIDIA CUDA, vLLM |
| Managed inference | Microsoft Foundry / Azure OpenAI |
| Persistence | PostgreSQL |
| Distributed caching | Redis |
| Observability | OpenTelemetry, Prometheus-compatible metrics |
| Automated testing | pytest |
| Security validation | Gitleaks, Trivy, privacy checks |
| Version control | Git, GitHub |

Terraform, managed Kubernetes and additional cloud
services are not completed V1 capabilities.

## Validated Local Inference Environment

| Component | Configuration |
|---|---|
| GPU | NVIDIA GeForce RTX 5080 |
| Architecture | Blackwell SM 120 |
| CUDA | 13.0 |
| vLLM | 0.34.0 |
| PyTorch | 2.14.0 |
| Model | Qwen3.5-4B |
| Precision | BF16 |

## Experimental Results

### EXP-018 — Application performance

Each workload and concurrency combination used
100 measured requests, with no recorded failures.

| Concurrency | Repeated req/s | Unique req/s |
|---:|---:|---:|
| 1 | 2.53 | 2.34 |
| 2 | 4.77 | 4.41 |
| 4 | 8.66 | 8.01 |
| 8 | 13.80 | 12.96 |
| 16 | 20.29 | 19.16 |

[Experiment methodology and results](experiments/application-performance/)

### EXP-024 — L1 caching

Repeated requests, concurrency 16:

| Metric | Without L1 | With L1 |
|---|---:|---:|
| Throughput (req/s) | 20.65 | 558.74 |
| P95 latency (ms) | 810.35 | 82.91 |

- Throughput improvement: 27.06x.
- P95 latency reduction: 89.77%.

For unique requests at concurrency 16, throughput
changed from 18.96 to 19.14 requests per second.

The caching benefit depends on valid reuse opportunities.
The observed difference for unique requests does not
establish a statistically significant improvement.

[Experiment methodology and results](experiments/l1-cache/)

### EXP-027 — Distributed coordination

| Application replicas | Requests | Generations | Deliveries |
|---:|---:|---:|---:|
| 1 | 16 | 1 | 16 |
| 2 | 32 | 1 | 32 |
| 4 | 64 | 1 | 64 |

Equivalent concurrent requests shared generation results
under the tested conditions.

This is not a general exactly-once execution guarantee.

[Experiment methodology and results](experiments/distributed-single-flight/)

### EXP-036 — Observability overhead

Full trace sampling exceeded the selected L1 throughput
overhead threshold.

A 10% trace sampling configuration passed the selected
performance thresholds in the subsequent laboratory run.

These observations do not establish statistical significance.

[Observability experiments](experiments/observability/)

### EXP-037 — Real inference provider independence

The same application revision was validated against
two real inference providers using both REST contracts.

Selected V2 observations:

| Metric | Local vLLM | Azure OpenAI |
|---|---:|---:|
| Model | Qwen3.5-4B | GPT-5.4 mini |
| HTTP status | 200 | 200 |
| Input tokens | 268 | 242 |
| Output tokens | 29 | 44 |
| Inference latency (ms) | 350.48 | 905.48 |

Different models and execution environments were used.
These individual observations are not comparative
performance benchmarks or model quality evaluations.

### EXP-038 — Hybrid persistence

An Azure-generated description was successfully persisted
using the existing local PostgreSQL repositories.

Generation identity, delivery identity and the generation
fingerprint were reconciled against the API response.

No database schema modification was required.

Three successful Azure inference requests had an estimated
cumulative token cost of EUR 0.00112423, excluding other
infrastructure costs and pending billing reconciliation.

[Foundry and hybrid persistence experiments](experiments/foundry/)

## Cloud Deployment Retrospective

Azure OpenAI integration was functionally validated
using Microsoft Entra ID authentication.

A security-policy-validated application image was
published to Azure Container Registry.

Azure App Service, network integration and Managed
Identity role assignments were subsequently provisioned.

However, the final hosted application execution and
Managed Identity inference experiments (EXP-039 and
EXP-040) were deliberately cancelled before execution.

The experimental Azure resources were dismantled.

Infrastructure had been provisioned using Azure CLI
and locally generated ARM templates rather than a
complete version-controlled IaC implementation.

This exposed an important architectural limitation:

**Application portability does not guarantee
infrastructure portability.**

V1 is preserved as the functional engineering foundation.
Further cloud deployment work is suspended pending
architectural review.

## V2 — Architectural Direction

V2 is a proposed architectural evolution, not a
completed implementation.

Its objectives include:

- Explicit platform capability contracts.
- Infrastructure as Code from the first resource.
- Provider-specific implementations behind clear boundaries.
- Reproducible deployment and teardown.
- Workload identity and least privilege.
- Provider conformance testing.
- Data portability and documented exit strategies.
- Security, observability and FinOps by design.

Azure, AWS, Google Cloud, private infrastructure and
future providers should be deployment choices rather
than foundational application dependencies.

The choice of abstraction must be justified by
real requirements and validated experimentally.

## Reproducing the Application Tests

With Python 3.12 and uv installed:

    uv sync --locked

    uv run --locked pytest \
      -W error \
      --cov=genai_platform \
      --cov-branch \
      --cov-report=term-missing \
      --cov-fail-under=100

The automated application test suite does not require
provisioning Azure infrastructure.

Performance and integration experiments have additional
environment-specific prerequisites documented in their
respective directories.

Cloud experiments may incur charges and must not be
executed without an appropriate authorized environment.

Some original cloud experiments were executed using
experimental scripts rather than committed standalone
automation.

## Engineering Documentation

- [Architecture Decision Records](docs/adr/)
- [Experimental methodology and results](experiments/)
- [Model independence](experiments/model-independence/)
- [Persistence integration](experiments/persistence-integration/)
- [Persistence performance](experiments/persistence-performance/)
- [Distributed caching](experiments/l2-cache/)
- [Distributed coordination](experiments/distributed-single-flight/)
- [Container hardening](experiments/container-hardening/)

## Security and Privacy

The laboratory includes secret detection, privacy checks,
container vulnerability policies and restricted runtime
permissions.

Published artifacts must contain only information
appropriate for external technical review.

Credentials, private infrastructure identifiers,
internal network information and unrelated customer
or employer data must never be published.

Passing a security policy does not imply the absence
of vulnerabilities.

## Limitations

- Full cloud application hosting was not validated.
- Managed Identity inference was not validated.
- Complete declarative cloud IaC was not implemented.
- Cross-cloud infrastructure portability was not demonstrated.
- Redis coordination requires explicit compatibility checks.
- Production authentication, availability and recovery
  require additional engineering and validation.
- Experimental performance results are workload-specific.
- Complete application coverage does not guarantee
  the absence of defects.

## License

Source code is licensed under Apache-2.0.
See [LICENSE](LICENSE).

Separately published article text and original editorial
illustrations retain their respective copyright notices.

---

**Build for capabilities, not vendors.**

**Deploy anywhere. Depend only on explicit contracts.**
