# Local Docker Compose Operations

## Prerequisites

- Docker Engine and Docker Compose.
- NVIDIA GPU and compatible host driver.
- NVIDIA Container Toolkit.
- Application and inference images available locally.
- External model cache volume.

## Prepare images and volume

Build the application image:

    docker compose build api

Retrieve the pinned inference image:

    docker compose pull --policy always inference

Create the external volume if it does not exist:

    docker volume create genai-lab-model-cache

Run the application vulnerability security gate
after preparing the Trivy vulnerability database:

    ./scripts/security/check-vulnerabilities.sh

## Validate configuration

    docker compose config --quiet

## Start the platform

    docker compose up -d --no-build --pull never \
      --wait --wait-timeout 600

## Inspect platform status

    docker compose ps

## Validate normal operation

    python3 scripts/operations/smoke-test.py

## Controlled inference outage

This procedure intentionally interrupts inference.
Use it only in a local test environment.

    docker compose stop inference

Validate degraded operation:

    python3 scripts/operations/smoke-test.py \
      --expect-unavailable

## Restore inference

Restore the service even if the degraded operation
test reports an error:

    docker compose up -d --no-build --pull never \
      --wait --wait-timeout 600 inference

    python3 scripts/operations/smoke-test.py

## Stop the platform

    docker compose down

The external model cache volume is retained.

## Security considerations

The application is published on loopback only.

The inference service has no published host port.

The application runs without root privileges,
with a read-only root filesystem and dropped capabilities.

The bridge network permits outbound communication.
Disabling telemetry does not guarantee offline operation.

The local deployment is not approved for public
production use.
