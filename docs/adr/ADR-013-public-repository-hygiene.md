# ADR-013: Public Repository Hygiene

## Status

Accepted

## Context

Public engineering artifacts must be reproducible
without disclosing private infrastructure details.

## Decision

Implement independent secret detection and
privacy validation controls.

## Controls

- Gitleaks.
- Custom privacy checker.
- Private identifier denylist outside version control.
- Pre-commit validation.
- CI security gates.
- Manual publication review.

## Experimental Evidence

Gitleaks successfully detected a synthetic
credential during a controlled self-test.

The privacy checker passed nine test cases
covering sensitive identifiers and clean content.

An unreadable Gitleaks scan target returned a
successful exit code despite scanning zero bytes.

Additional fail-closed checks were implemented
to reject incomplete or empty scans.

## Consequences

Security controls require their own regression tests.

Local Git hooks can be bypassed, so independent
CI validation remains necessary.

## Remaining Work

- Exact staged-content validation.
- Pre-commit integration.
- CI security gate.
- Dependency and container vulnerability scanning.
