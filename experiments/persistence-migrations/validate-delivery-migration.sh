#!/usr/bin/env bash

# Validate an additive migration against restored historical data.

set -euo pipefail
umask 077

ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"

BACKUP="$(realpath "${1:?Backup directory required}")"
RESULT="$(realpath "${2:?Result directory required}")"

test -d "$RESULT"

PG_IMAGE="sha256:38bc685e0dbcfe1021bf37d92cf0a803b19543515992f8c633c5aee5eaf91193"
API_IMAGE="sha256:b72d60b20ad1a94477976301b04b3ca5805ac4ba5b3af7ffffedd70bd9829147"

docker image inspect "$PG_IMAGE" >/dev/null
docker image inspect "$API_IMAGE" >/dev/null

(
    cd "$BACKUP"
    sha256sum -c backup.sha256
)

WORK="$(mktemp -d)"
SUFFIX="${WORK##*.}"

DB="genai-delivery-db-$SUFFIX"
API="genai-delivery-v1-$SUFFIX"
NETWORK="genai-delivery-network-$SUFFIX"
VOLUME="genai-delivery-data-$SUFFIX"

cleanup() {
    docker rm -f "$API" >/dev/null 2>&1 || true
    docker rm -f "$DB" >/dev/null 2>&1 || true
    docker volume rm "$VOLUME" >/dev/null 2>&1 || true
    docker network rm "$NETWORK" >/dev/null 2>&1 || true
    rm -rf -- "$WORK"
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

CONTAINERS=(
    genai-lab-api-1
    genai-lab-inference-1
    genai-lab-postgres-1
)

docker inspect \
    --format '{{.Id}} {{.State.StartedAt}}' \
    "${CONTAINERS[@]}" \
    > "$RESULT/containers-before.txt"

echo "=== ISOLATED DATABASE ENVIRONMENT ==="

for ROLE in admin migrator runtime; do
    python3 -c 'import secrets; print(secrets.token_hex(32))' \
        > "$WORK/$ROLE-password"

    chmod 0444 "$WORK/$ROLE-password"
done

docker network create --internal "$NETWORK" >/dev/null
docker volume create "$VOLUME" >/dev/null

docker run -d \
    --name "$DB" \
    --pull=never \
    --network "$NETWORK" \
    --network-alias postgres \
    --restart no \
    --user 70:70 \
    --read-only \
    --cap-drop ALL \
    --security-opt no-new-privileges:true \
    --shm-size 128m \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,mode=1777 \
    --tmpfs /var/run/postgresql:rw,noexec,nosuid,nodev,uid=70,gid=70,mode=3775 \
    --mount "type=volume,source=$VOLUME,target=/var/lib/postgresql/data" \
    --mount "type=bind,source=$WORK/admin-password,target=/run/secrets/password,readonly" \
    -e POSTGRES_USER=lab_admin \
    -e POSTGRES_DB=genai_platform \
    -e POSTGRES_PASSWORD_FILE=/run/secrets/password \
    -e POSTGRES_HOST_AUTH_METHOD=scram-sha-256 \
    -e 'POSTGRES_INITDB_ARGS=--auth-local=scram-sha-256 --auth-host=scram-sha-256' \
    "$PG_IMAGE" >/dev/null

admin_exec() {
    docker exec -i "$DB" /bin/sh -ec '
        export PGPASSWORD="$(cat /run/secrets/password)"
        export PGOPTIONS="-c timezone=UTC -c extra_float_digits=3"
        exec "$@"
    ' sh "$@"
}

admin_sql() {
    admin_exec psql \
        -X -w -v ON_ERROR_STOP=1 \
        -h 127.0.0.1 \
        -U lab_admin \
        -d genai_platform "$@"
}

READY=0

for attempt in $(seq 1 60); do
    if admin_sql -Atc 'SELECT 1' >/dev/null 2>&1; then
        READY=1
        break
    fi

    sleep 1
done

test "$READY" = 1

echo "ISOLATED DATABASE: PASS"

echo "=== ROLE BOOTSTRAP ==="

if python3 - "$WORK" <<'PYTHON' | admin_sql > "$WORK/bootstrap.log" 2>&1
import sys
from pathlib import Path

directory = Path(sys.argv[1])

migration = (directory / "migrator-password").read_text().strip()
runtime = (directory / "runtime-password").read_text().strip()

print(f"\\set migration_password '{migration}'")
print(f"\\set runtime_password '{runtime}'")

print(
    Path("scripts/operations/postgres/bootstrap-roles.sql")
    .read_text()
)
PYTHON
then
    echo "DATABASE ROLE BOOTSTRAP: PASS"
else
    echo "DATABASE ROLE BOOTSTRAP: FAIL"
    exit 1
fi

# Remove only the empty schema in the disposable database.
# The restored archive contains its original schema definition.

admin_sql -c 'DROP SCHEMA genai RESTRICT;'

echo "=== RESTORE HISTORICAL DATABASE ==="

admin_exec pg_restore \
    --exit-on-error \
    --single-transaction \
    --no-password \
    -h 127.0.0.1 \
    -U lab_admin \
    -d genai_platform \
    < "$BACKUP/genai_platform.dump"

generation_hash() {
    admin_sql -Atc \
        'SELECT to_jsonb(g)::text
         FROM genai.generations AS g
         ORDER BY generation_id;' |
        sha256sum
}

schema_snapshot() {
    admin_exec pg_dump \
        --schema-only \
        --no-password \
        -h 127.0.0.1 \
        -U lab_admin \
        -d genai_platform |
        sed '/^\\restrict /d; /^\\unrestrict /d'
}

revision() {
    admin_sql -Atc \
        'SELECT version_num FROM genai.alembic_version'
}

test "$(revision)" = "0001_generations"

test "$(admin_sql -Atc \
    'SELECT count(*) FROM genai.generations')" = "2999"

generation_hash > "$RESULT/restored-data.sha256"
schema_snapshot > "$RESULT/restored-schema.sql"

cmp \
    "$BACKUP/source-before-data.sha256" \
    "$RESULT/restored-data.sha256"

cmp \
    "$BACKUP/source-before-schema.sql" \
    "$RESULT/restored-schema.sql"

echo "HISTORICAL DATA AND SCHEMA RESTORED: PASS"

client() {
    local ROLE="$1"
    shift

    docker run --rm -i \
        --pull=never \
        --network "$NETWORK" \
        --user 10001:10001 \
        --read-only \
        --cap-drop ALL \
        --security-opt no-new-privileges:true \
        --mount "type=bind,source=$ROOT/src,target=/work/src,readonly" \
        --mount "type=bind,source=$ROOT/migrations,target=/work/migrations,readonly" \
        --mount "type=bind,source=$ROOT/alembic.ini,target=/work/alembic.ini,readonly" \
        --mount "type=bind,source=$WORK/$ROLE-password,target=/run/secrets/password,readonly" \
        -e PYTHONPATH=/work/src \
        -e PYTHONDONTWRITEBYTECODE=1 \
        -e GENAI_DB_MIGRATION_PASSWORD_FILE=/run/secrets/password \
        -e GENAI_DB_HOST=postgres \
        --workdir /work \
        --entrypoint python \
        "$API_IMAGE" "$@"
}

echo "=== ADDITIVE MIGRATION 0002 ==="

client migrator -m alembic upgrade 0002_generation_deliveries
client migrator -m alembic current
client migrator -m alembic check

test "$(revision)" = "0002_generation_deliveries"

test "$(admin_sql -Atc \
    'SELECT count(*) FROM genai.generation_deliveries')" = "0"

generation_hash > "$RESULT/upgraded-data.sha256"

cmp \
    "$RESULT/restored-data.sha256" \
    "$RESULT/upgraded-data.sha256"

echo "ADDITIVE MIGRATION: PASS"
echo "SCHEMA DRIFT CHECK: PASS"
echo "HISTORICAL GENERATIONS UNCHANGED: PASS"

echo "=== DELIVERY AUTHORIZATION AND INTEGRITY ==="

client runtime - \
    < "$ROOT/experiments/persistence-migrations/validate-delivery-integrity.py"

echo "=== FOREIGN KEY DELETE PROTECTION ==="

admin_sql <<'SQL'
DO $$
BEGIN
    BEGIN
        DELETE FROM genai.generations
        WHERE generation_id = (
            SELECT generation_id
            FROM genai.generation_deliveries
            LIMIT 1
        );

        RAISE EXCEPTION 'Referenced generation deletion succeeded';
    EXCEPTION
        WHEN foreign_key_violation THEN
            RAISE NOTICE 'Referenced generation deletion rejected';
    END;
END
$$;
SQL

test "$(admin_sql -Atc \
    'SELECT count(*) FROM genai.generations')" = "2999"

echo "FOREIGN KEY DELETE RESTRICTION: PASS"

echo "=== HISTORICAL APPLICATION COMPATIBILITY ==="

docker create \
    --name "$API" \
    --pull=never \
    --network "$NETWORK" \
    --restart no \
    --user 10001:10001 \
    --read-only \
    --cap-drop ALL \
    --security-opt no-new-privileges:true \
    --mount "type=bind,source=$WORK/runtime-password,target=/run/secrets/postgres_runtime_password,readonly" \
    -e GENAI_INFERENCE_BASE_URL=http://inference:8000 \
    -e GENAI_INFERENCE_PROVIDER=vllm \
    -e GENAI_INFERENCE_PROFILE_ID=retail-fast \
    -e GENAI_INFERENCE_MODEL_ID=Qwen/Qwen3.5-4B \
    -e GENAI_INFERENCE_MODEL_REVISION=851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a \
    -e GENAI_INFERENCE_DEPLOYMENT_VERSION=exp-019-qwen35-pinned-v1 \
    -e GENAI_PERSISTENCE_ENABLED=true \
    -e GENAI_DB_HOST=postgres \
    -e GENAI_DB_PORT=5432 \
    -e GENAI_DB_NAME=genai_platform \
    -e GENAI_DB_USER=genai_runtime \
    -e GENAI_DB_PASSWORD_FILE=/run/secrets/postgres_runtime_password \
    "$API_IMAGE" >/dev/null

# Only the disposable API joins the existing inference network.
# Its database remains on the isolated migration network.

docker network connect genai-lab_backend "$API"

docker start "$API" >/dev/null

READY=0

for attempt in $(seq 1 60); do
    if docker exec "$API" python -c '
import urllib.request

with urllib.request.urlopen(
    "http://127.0.0.1:8000/health/ready", timeout=5
) as response:
    assert response.status == 200
' >/dev/null 2>&1
    then
        READY=1
        break
    fi

    sleep 1
done

test "$READY" = 1

docker exec -i "$API" python - <<'PYTHON' \
    > "$RESULT/v1-response.json"
import json
import urllib.request
from uuid import UUID

payload = {
    "product_id": "migration-v1-compatibility",
    "name": "Sterling Silver Bracelet",
    "category": "jewellery",
    "attributes": {"material": "sterling silver"},
    "language": "en-GB",
    "tone": "elegant",
    "max_words": 80,
}

request = urllib.request.Request(
    "http://127.0.0.1:8000/v1/descriptions/generate",
    data=json.dumps(payload).encode(),
    headers={"Content-Type": "application/json"},
    method="POST",
)

with urllib.request.urlopen(request, timeout=100) as response:
    assert response.status == 200
    body = json.load(response)

UUID(body["generation_id"])

assert body["product_id"] == payload["product_id"]
assert body["description"]
assert body["metadata"]["cache_status"] == "DISABLED"
assert "delivery_id" not in body

print(json.dumps(body, indent=2))
PYTHON

GENERATION_ID="$(python3 - "$RESULT/v1-response.json" <<'PYTHON'
import json
import sys
from uuid import UUID

with open(sys.argv[1]) as stream:
    print(UUID(json.load(stream)["generation_id"]))
PYTHON
)"

test "$(admin_sql -Atc \
    "SELECT count(*) FROM genai.generations
     WHERE generation_id = '$GENERATION_ID'
     AND product_id = 'migration-v1-compatibility'")" = "1"

test "$(admin_sql -Atc \
    'SELECT count(*) FROM genai.generations')" = "3000"

test "$(admin_sql -Atc \
    'SELECT count(*) FROM genai.generation_deliveries')" = "5"

echo "HISTORICAL V1 HTTP GENERATION: PASS"
echo "HISTORICAL V1 PERSISTENCE: PASS"
echo "NO FABRICATED V1 DELIVERY: PASS"

docker stop --timeout 120 "$API" >/dev/null

generation_hash > "$RESULT/pre-downgrade-data.sha256"

echo "=== DELIVERY-ONLY DOWNGRADE ==="

client migrator -m alembic downgrade 0001_generations

test "$(revision)" = "0001_generations"

test "$(admin_sql -Atc \
    "SELECT to_regclass('genai.generation_deliveries') IS NULL")" = "t"

generation_hash > "$RESULT/downgraded-data.sha256"
schema_snapshot > "$RESULT/downgraded-schema.sql"

cmp \
    "$RESULT/pre-downgrade-data.sha256" \
    "$RESULT/downgraded-data.sha256"

cmp \
    "$RESULT/restored-schema.sql" \
    "$RESULT/downgraded-schema.sql"

echo "DELIVERY-ONLY DOWNGRADE: PASS"
echo "ORIGINAL GENERATIONS PRESERVED: PASS"
echo "HISTORICAL SCHEMA RESTORED: PASS"

echo "=== RE-UPGRADE ==="

client migrator -m alembic upgrade 0002_generation_deliveries
client migrator -m alembic check

test "$(revision)" = "0002_generation_deliveries"

test "$(admin_sql -Atc \
    'SELECT count(*) FROM genai.generation_deliveries')" = "0"

generation_hash > "$RESULT/reupgraded-data.sha256"

cmp \
    "$RESULT/pre-downgrade-data.sha256" \
    "$RESULT/reupgraded-data.sha256"

echo "RE-UPGRADE: PASS"
echo "NO HISTORICAL DELIVERY BACKFILL: PASS"

cleanup
trap - EXIT

! docker container inspect "$API" >/dev/null 2>&1
! docker container inspect "$DB" >/dev/null 2>&1
! docker volume inspect "$VOLUME" >/dev/null 2>&1
! docker network inspect "$NETWORK" >/dev/null 2>&1

echo "ISOLATED ENVIRONMENT CLEANUP: PASS"

docker inspect \
    --format '{{.Id}} {{.State.StartedAt}}' \
    "${CONTAINERS[@]}" \
    > "$RESULT/containers-after.txt"

cmp \
    "$RESULT/containers-before.txt" \
    "$RESULT/containers-after.txt"

echo "PERMANENT CONTAINERS UNCHANGED: PASS"
echo "LIVE DELIVERY MIGRATION VALIDATION: PASS"
