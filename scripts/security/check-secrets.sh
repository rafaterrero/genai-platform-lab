#!/usr/bin/env bash

set -euo pipefail

IMAGE="ghcr.io/gitleaks/gitleaks:v8.30.1"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

SCAN_LOG="$(mktemp)"
trap 'rm -f "$SCAN_LOG"' EXIT

echo "=== SECRET DETECTION ==="

EXIT_CODE=0

docker run --rm \
  --pull=never \
  --network none \
  --read-only \
  --user "$(id -u):$(id -g)" \
  --cap-drop ALL \
  --security-opt no-new-privileges \
  -v "${ROOT_DIR}:/repo:ro" \
  "$IMAGE" \
  dir /repo \
  --config /repo/.gitleaks.toml \
  --redact=100 \
  --no-banner \
  --exit-code 23 \
  > "$SCAN_LOG" 2>&1 || EXIT_CODE=$?

cat "$SCAN_LOG"

if grep -Eqi \
  'permission denied|skipping directory|skipping file' \
  "$SCAN_LOG"; then
    echo "SECRET DETECTION: FAIL - Incomplete scan"
    exit 1
fi

if ! grep -Eq \
  'scanned ~?[1-9][0-9.,]* bytes' \
  "$SCAN_LOG"; then
    echo "SECRET DETECTION: FAIL - Scan volume not verified"
    exit 1
fi

case "$EXIT_CODE" in
    0)
        echo "SECRET DETECTION: PASS"
        ;;
    23)
        echo "SECRET DETECTION: FAIL - Secrets detected"
        exit 1
        ;;
    *)
        echo "SECRET DETECTION: FAIL - Scanner error"
        exit 1
        ;;
esac
