# ADR-001: Local-First Development

## Status

Accepted

## Context

The project requires practical validation of
generative AI infrastructure while controlling
initial cloud expenditure.

## Decision

Develop and validate GPU inference locally using
isolated Docker containers before deploying
application workloads to Azure.

## Rationale

- Reduce cloud expenditure.
- Isolate software dependencies.
- Avoid unnecessary host modifications.
- Enable reproducible experiments.

## Validation

- Docker GPU visibility: PASS.
- Native CUDA execution: PASS.
- PyTorch BF16 execution: PASS.
- vLLM CUDA 13 execution: PASS.
- Real LLM inference: PASS.

## Consequences

Local and cloud performance must be measured
independently because hardware and operational
characteristics may differ.
