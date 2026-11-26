# Container Hardening Experiments

Date: 2026-11-26

## Objective

Reduce the application container attack surface through
evidence-driven base image selection, runtime dependency
minimization and targeted security updates.

## Results

| Metric | Bookworm | Trixie base | Trixie candidate | Hardened |
|---|---:|---:|---:|---:|
| Total findings | 388 | 231 | 225 | 222 |
| Critical | 2 | 0 | 0 | 0 |
| High | 100 | 54 | 54 | 53 |
| Medium | 153 | 84 | 79 | 79 |
| Low | 115 | 78 | 77 | 77 |
| Unknown | 18 | 15 | 15 | 13 |
| Available fixes | 6 | 9 | 3 | 0 |

## Scanner

- Trivy version: 0.76.2
- Vulnerability database schema: 2
- Database updated: 2026-11-26 19:04:08 UTC
- Comparison method: offline scanning with a shared database
- Docker daemon access from scanner: none

## Outcome

- Total findings reduced by 42.8%.
- Unique vulnerability IDs reduced from 178 to 99.
- Critical findings reduced from 2 to 0.
- Global pip removed from the effective runtime filesystem.
- Targeted security updates applied.
- Final image size: 142151260 bytes.
- Provisional vulnerability gate: PASS.

## Runtime validation

- Python 3.12.16.
- Non-root UID/GID 10001.
- Read-only root filesystem.
- All Linux capabilities dropped.
- No new privileges.
- Network-isolated startup.
- Healthy application container.
- Liveness: HTTP 200.
- Readiness without inference: HTTP 503.

## Limitations

Scanner findings do not establish exploitability.
53 residual high-severity findings remain.

Python ensurepip remains available.

Package removal does not erase historical image layers.

Build-time dependency resolution and Debian repository
availability require further reproducibility controls.

The inference image requires a separate security assessment.

The provisional security gate does not constitute
production release approval.

## Experimental Dockerfiles

Dockerfile.bookworm and Dockerfile.trixie are retained
for historical reference.

The canonical hardened Dockerfile is located at the
repository root.
