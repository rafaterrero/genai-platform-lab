# Security Policy

## Scope

This project is an experimental engineering lab,
not a certified production-ready platform.

## Security Principles

- Least privilege.
- Explicit trust boundaries.
- No hardcoded credentials.
- Controlled inference resource consumption.
- Isolated service communication.
- Dependency and container security scanning.
- Reproducible infrastructure deployment.

## Mandatory Security Controls

- Gitleaks secret detection.
- Repository privacy validation.
- Pre-commit security checks.
- CI security gates.
- Dependency vulnerability scanning.
- Container vulnerability scanning.

## Fail-Closed Policy

Security checks must reject detected secrets,
inaccessible scan targets, empty scans and
unverified execution results.

## Publication Policy

Never publish personal information, private
infrastructure identifiers, raw infrastructure
logs, credentials or cloud account identifiers.

All experimental artifacts must be sanitized
before publication.

## Vulnerability Reporting

Do not disclose sensitive vulnerability details
or credentials through public issues.
