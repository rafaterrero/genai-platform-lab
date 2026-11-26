# GenAI Platform Engineering Lab

A production-oriented engineering lab for designing,
deploying, securing, observing and benchmarking
generative AI platforms on Azure.

## Business Use Case

Generate accurate retail and e-commerce product
descriptions from structured product attributes.

## Engineering Objectives

- Provider-independent inference.
- Containerized GPU model serving.
- Multi-layer application caching.
- Reproducible performance benchmarks.
- Cloud-native deployment on Azure.
- Infrastructure as Code.
- Security and observability by design.
- Cost-aware infrastructure management.

## Technology Stack

- Python, FastAPI and Pydantic
- Docker
- NVIDIA CUDA and vLLM
- Redis and PostgreSQL
- OpenTelemetry
- pytest, Locust and k6
- Azure App Service
- Azure Kubernetes Service
- Azure API Management
- Terraform
- GitHub Actions
- Gitleaks and Trivy

## Validated Inference Environment

| Component | Version |
|---|---|
| GPU | NVIDIA GeForce RTX 5080 |
| Architecture | Blackwell SM 120 |
| CUDA | 13.0 |
| vLLM | 0.34.0 |
| PyTorch | 2.14.0 |
| Model | Qwen3.5-4B |
| Precision | BF16 |

## Preliminary Experimental Results

Sequential inference with repeated prompts,
three warm-up requests and ten measured requests.

| Model | Mean latency | Output tokens/s |
|---|---:|---:|
| Qwen3-4B-Instruct-2507 | 680.17 ms | 97.04 |
| Qwen3.5-4B | 784.18 ms | 93.09 |

These are preliminary end-to-end measurements
with prefix caching enabled and concurrency of one.
They are not production capacity guarantees.

## Project Status

- Local GPU compatibility: validated.
- Model serving: validated.
- Preliminary inference benchmarks: completed.
- Secret detection: validated.
- Privacy validation: validated.
- Application API: planned.
- Multi-layer caching: planned.
- Cloud deployment: planned.

## Security and Privacy

Published artifacts must contain only technical
information required for reproducibility.

Credentials, personal identifiers, private network
information and unrelated infrastructure details
must never be committed.

## Documentation

Architecture decisions, experiments and operational
procedures are maintained under `docs/`.
