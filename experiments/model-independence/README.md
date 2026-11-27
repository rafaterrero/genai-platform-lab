# EXP-019 — Model Independence and Performance Regression

Date: 2026-11-27
Status: PASS

## Objective

Validate configuration-driven model switching without
changing the application image, business logic or REST
contract.

## Application

- Source revision: efb511a.
- Automated tests: 290 passing.
- Application statement and branch coverage: 100%.
- Application image size: 142189848 bytes.
- Previous application image retained for rollback.

Application image ID:

    sha256:4e3b8b8d92bd7160408e66eafd48a2067f04efea10ce7bcd33e6f14521ea1fee

## Performance regression

The original EXP-018 workload was repeated using the
refactored application and the same inference container.

- 1000 successful measured requests.
- Ten reconciled scenarios.
- Zero HTTP errors.
- Zero preemptions.
- Zero admission rejections.
- Worst throughput regression: 0.514 percent.
- Worst P95 latency regression: 0.642 percent.
- All predefined acceptance thresholds met.

## Model switching

| Stage | Model | Fingerprint prefix |
|---|---|---|
| A0 | Qwen3.5-4B, unpinned | 1bf6cbc7b7f0 |
| A1 | Qwen3.5-4B, pinned | 7b908c5d15fa |
| B | Qwen3-4B-Instruct-2507, pinned | 9ecc1ac7f899 |
| A2 | Qwen3.5-4B, restored | 7b908c5d15fa |

Both pinned deployments used explicit model and tokenizer
revisions and Hugging Face offline mode.

The same application image was used throughout switching.

The restored A2 fingerprint exactly matched A1.

Complete provenance records are available in results/.

## Restoration

- Inference service healthy: 127.8 seconds.
- Application service healthy: 5.7 seconds.
- Total restoration procedure: 136 seconds.
- REST smoke test: PASS.

## Security

Both application images were scanned using the same
updated Trivy vulnerability database.

- 222 findings per image.
- 99 unique vulnerability IDs.
- Zero critical findings.
- 53 high-severity findings.
- Zero available fixes reported.
- Zero blockers under the provisional laboratory policy.

Aggregate finding counts were unchanged.

## Reproducibility

The original Compose configuration and experimental
overrides are preserved in deployment/.

Run experimental Compose configurations from the
repository root using an explicit project directory.

The main Compose configuration uses the validated
pinned Model A deployment.

The application image must be available locally before
starting Compose with image pulling disabled.

## Limitations

- Two models from the same model family.
- One inference provider.
- No cryptographic verification of model weights.
- No statistical equivalence claim.
- No horizontal replica scaling validation.
- No distributed cache implementation yet.
- Offline model loading is not network isolation.
- Residual security risks require production assessment.
- Restoration includes a planned service interruption.

## Conclusion

Configuration-driven model switching and deterministic
generation identity recovery were validated.

No relevant performance regression was observed under
the tested workload.

## Next phase

Provider-independent PostgreSQL persistence.
