#!/usr/bin/env bash

set -euo pipefail

ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"

DB="genai-lab-postgres-1"
API="genai-persistence-candidate-api-1"
RECOVERY_NEEDED=0

recover_database() {
    docker start "$DB" >/dev/null || return 1

    for attempt in $(seq 1 60); do
        if curl -fsS --max-time 8 \
            http://127.0.0.1:18002/health/ready \
            >/dev/null 2>&1
        then
            echo "DATABASE READINESS RECOVERED: PASS"
            return 0
        fi

        sleep 2
    done

    echo "DATABASE READINESS RECOVERY: FAIL"
    return 1
}

cleanup() {
    local status=$?

    trap - EXIT

    if [ "$RECOVERY_NEEDED" = "1" ]; then
        echo "=== EMERGENCY DATABASE RECOVERY ==="

        if ! recover_database; then
            echo "MANUAL DATABASE RECOVERY REQUIRED"
            status=1
        fi
    fi

    exit "$status"
}

trap cleanup EXIT

database_count() {
    docker exec "$DB" /bin/sh -ec '
        export PGPASSWORD="$(cat /run/secrets/postgres_admin_password)"

        exec psql -X -w -At \
            -v ON_ERROR_STOP=1 \
            -h 127.0.0.1 \
            -U lab_admin \
            -d genai_platform \
            -c "SELECT count(*) FROM genai.generations"
    '
}

http_status() {
    curl -sS \
        --max-time 10 \
        --output /dev/null \
        --write-out '%{http_code}' \
        "$1"
}

echo "=== PREFLIGHT ==="

test "$(http_status \
    http://127.0.0.1:18001/health/ready)" = "200"

test "$(http_status \
    http://127.0.0.1:18002/health/ready)" = "200"

BEFORE_COUNT="$(database_count)"

BEFORE="$(docker inspect \
    --format '{{.Id}} {{.State.StartedAt}}' \
    "$API" \
    genai-lab-api-1 \
    genai-lab-inference-1)"

echo "Initial database records: $BEFORE_COUNT"
echo "PREFLIGHT: PASS"

echo "=== CONTROLLED DATABASE OUTAGE ==="

RECOVERY_NEEDED=1

docker stop --timeout 60 "$DB"

test "$(docker inspect "$DB" \
    --format '{{.State.ExitCode}}')" = "0"

test "$(http_status \
    http://127.0.0.1:18002/health/live)" = "200"

echo "CANDIDATE LIVENESS DURING OUTAGE: PASS"

test "$(http_status \
    http://127.0.0.1:18002/health/ready)" = "503"

echo "CANDIDATE READINESS DURING OUTAGE: PASS"

test "$(http_status \
    http://127.0.0.1:18001/health/ready)" = "200"

echo "ORIGINAL API READINESS: PASS"

echo "=== GENERATION DURING DATABASE OUTAGE ==="

python3 - <<'PYTHON'
import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

payload = {
    "product_id": "database-outage-validation",
    "name": "Synthetic Bracelet",
    "category": "jewellery",
    "attributes": {"material": "silver"},
    "language": "en-GB",
    "tone": "elegant",
    "max_words": 80,
}

def request_generation(port):
    request = Request(
        f"http://127.0.0.1:{port}/v1/descriptions/generate",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urlopen(request, timeout=105) as response:
        return response.status

assert request_generation(18001) == 200

print("PERSISTENCE-DISABLED GENERATION: PASS")

try:
    request_generation(18002)
except HTTPError as exc:
    body = json.load(exc)

    assert exc.code == 503, exc.code
    assert body["error"]["code"] == "PERSISTENCE_UNAVAILABLE"

    print("HTTP status:", exc.code)
    print("Error code:", body["error"]["code"])
else:
    raise AssertionError(
        "Generation unexpectedly succeeded during database outage"
    )

print("PERSISTENCE FAILURE NORMALIZATION: PASS")
print("NO FALSE HTTP SUCCESS: PASS")
PYTHON

echo "=== DATABASE RECOVERY ==="

recover_database

RECOVERY_NEEDED=0

test "$(database_count)" = "$BEFORE_COUNT"

echo "EXISTING RECORD COUNT PRESERVED: PASS"

echo "=== GENERATION AFTER RECOVERY ==="

uv run --locked python \
    experiments/persistence-integration/validate-end-to-end.py

AFTER_COUNT="$(database_count)"

test "$AFTER_COUNT" -eq "$((BEFORE_COUNT + 2))"

echo "NEW RECORDS AFTER RECOVERY: PASS"

AFTER="$(docker inspect \
    --format '{{.Id}} {{.State.StartedAt}}' \
    "$API" \
    genai-lab-api-1 \
    genai-lab-inference-1)"

test "$BEFORE" = "$AFTER"

echo "API AND INFERENCE CONTAINERS UNCHANGED: PASS"

echo "DATABASE OUTAGE AND RECOVERY: PASS"
