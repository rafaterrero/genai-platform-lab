#!/usr/bin/env bash

# Scan a container image without exposing the Docker socket.

set -euo pipefail

IMAGE="${1:-genai-platform-api:efb511a}"
PROFILE="${2:-python}"

case "$PROFILE" in
    python|os|go) ;;
    *)
        echo "Unsupported security profile" >&2
        exit 2
        ;;
esac
TRIVY_IMAGE="aquasec/trivy@sha256:8f6bb947dbc528902e11f2f5be52f7b519f6a39d5d148f41166f2040499768fb"
CACHE_VOLUME="genai-lab-trivy-cache"

EXTRA=()

if test "$PROFILE" = "go"; then
    EXTRA=(--go-target "${3:?Expected Go binary required}")
fi

docker image inspect "$IMAGE" >/dev/null

TEST_DIR="$(mktemp -d)"
trap 'rm -rf "$TEST_DIR"' EXIT

chmod 755 "$TEST_DIR"

echo "=== CONTAINER VULNERABILITY SCAN ==="
echo "Image: $IMAGE"
echo "Profile: $PROFILE"

docker save \
  --output "$TEST_DIR/image.tar" \
  "$IMAGE"

chmod 644 "$TEST_DIR/image.tar"

docker run --rm \
  --pull=never \
  --network none \
  --cap-drop ALL \
  --security-opt no-new-privileges \
  -v "$TEST_DIR:/scan:ro" \
  -v "$CACHE_VOLUME:/root/.cache/trivy" \
  "$TRIVY_IMAGE" \
  image \
  --input /scan/image.tar \
  --scanners vuln \
  --skip-db-update \
  --skip-java-db-update \
  --list-all-pkgs \
  --offline-scan \
  --format json \
  --exit-code 0 \
  > "$TEST_DIR/report.json"

python3 scripts/security/evaluate-vulnerabilities.py \
  "$TEST_DIR/report.json" --profile "$PROFILE" "${EXTRA[@]}"
