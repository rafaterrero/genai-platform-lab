# Container Orchestration Experiments

Date: 2026-11-26

## EXP-016: Containerized End-to-End Deployment

Status: PASS

### Architecture

- Independent FastAPI and vLLM containers.
- Docker Compose service discovery.
- Application port published on loopback only.
- No published inference service port.
- External persistent model cache volume.
- GPU acceleration for inference.

### Deployment measurements

| Metric | Observed value |
|---|---:|
| Migration-to-readiness | 135 s |
| Inference health | 128.4 s |
| Stack health | 133.4 s |
| HTTP generation latency | 493.984 ms |
| Internal generation latency | 477.629 ms |
| Input tokens | 275 |
| Output tokens | 34 |

### GPU memory snapshot

| Metric | Observed value |
|---|---:|
| Total memory | 16303 MiB |
| Used memory | 13114 MiB |
| Free memory | 2727 MiB |
| Compute utilization | 0% |

The GPU snapshot was captured after request completion.

### Runtime security

- Application UID/GID: 10001.
- Read-only root filesystem.
- All Linux capabilities dropped.
- No new privileges.
- Hugging Face telemetry disabled.

## EXP-017: Inference Failure and Recovery

Status: PASS

### Method

1. Execute the operational smoke test.
2. Stop the inference service.
3. Execute the smoke test in unavailable mode.
4. Start the inference service.
5. Execute the normal smoke test again.

### Results

| Metric | Normal | Unavailable | Recovered |
|---|---:|---:|---:|
| Liveness HTTP | 200 | 200 | 200 |
| Readiness HTTP | 200 | 503 | 200 |
| Generation HTTP | 200 | 503 | 200 |
| HTTP latency (ms) | 391.089 | 1.907 | 376.823 |

- Normalized unavailable error: INFERENCE_UNAVAILABLE.
- Inference recovery duration: 47 seconds.
- All operational smoke tests passed.

### Limitations

These measurements represent individual requests,
not statistically representative performance benchmarks.

Recovery was initiated manually.

The experiment does not establish high availability
or automatic recovery.

Initial deployment and container restart timings are
not directly equivalent.

Model revision pinning and persistence across container
recreation require further validation.

Production security approval remains pending.
