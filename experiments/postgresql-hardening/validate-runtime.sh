#!/usr/bin/env bash

set -euo pipefail

IMAGE="${1:-genai-platform-postgres:17.12-hardened}"
IMAGE_ID="$(docker image inspect "$IMAGE" --format '{{.Id}}')"

WORK_DIR="$(mktemp -d)"
SUFFIX="${WORK_DIR##*.}"
CONTAINER="genai-pg-test-$SUFFIX"
VOLUME="genai-pg-test-data-$SUFFIX"

cleanup() {
    docker rm -f -v "$CONTAINER" >/dev/null 2>&1 || true
    docker volume rm "$VOLUME" >/dev/null 2>&1 || true
    rm -rf "$WORK_DIR"
}

trap cleanup EXIT

echo "=== CANDIDATE IMAGE ==="
echo "$IMAGE_ID"

python3 -c 'import secrets; print(secrets.token_hex(32))' \
    > "$WORK_DIR/password"

chmod 0444 "$WORK_DIR/password"

docker volume create "$VOLUME" >/dev/null

start_database() {
    docker run -d \
        --name "$CONTAINER" \
        --pull=never \
        --network none \
        --user 70:70 \
        --read-only \
        --cap-drop ALL \
        --security-opt no-new-privileges:true \
        --tmpfs /tmp:rw,noexec,nosuid,nodev,mode=1777 \
        --tmpfs /var/run/postgresql:rw,noexec,nosuid,nodev,uid=70,gid=70,mode=3775 \
        --mount "type=volume,source=$VOLUME,target=/var/lib/postgresql/data" \
        --mount "type=bind,source=$WORK_DIR/password,target=/run/secrets/db_password,readonly" \
        --env POSTGRES_USER=lab_admin \
        --env POSTGRES_DB=lab_validation \
        --env POSTGRES_PASSWORD_FILE=/run/secrets/db_password \
        --env POSTGRES_HOST_AUTH_METHOD=scram-sha-256 \
        --env 'POSTGRES_INITDB_ARGS=--auth-local=scram-sha-256 --auth-host=scram-sha-256' \
        "$IMAGE_ID" >/dev/null
}

sql() {
    docker exec -i "$CONTAINER" /bin/sh -ec '
        export PGPASSWORD="$(cat /run/secrets/db_password)"
        exec psql -X -w -v ON_ERROR_STOP=1 \
            -h 127.0.0.1 \
            -U lab_admin \
            -d lab_validation "$@"
    ' sh "$@"
}

wait_database() {
    for attempt in $(seq 1 60); do
        if sql -Atc "SELECT 1" >/dev/null 2>&1; then
            echo "DATABASE READINESS: PASS"
            return 0
        fi

        sleep 1
    done

    echo "DATABASE READINESS: FAIL"
    docker logs --tail 40 "$CONTAINER"
    return 1
}

echo
echo "=== DATABASE INITIALIZATION ==="

start_database
wait_database

echo
echo "=== RUNTIME SECURITY ==="

docker exec "$CONTAINER" /bin/sh -ec '
    id

    test "$(id -u)" = "70"
    test "$(id -g)" = "70"
    test ! -e /usr/local/bin/gosu

    grep -E "^(Uid|Gid|CapEff|NoNewPrivs):" /proc/1/status

    grep -q "^CapEff:[[:space:]]*0000000000000000$" \
        /proc/1/status

    grep -q "^NoNewPrivs:[[:space:]]*1$" \
        /proc/1/status

    test -w "$PGDATA"
'

test "$(docker inspect "$CONTAINER" \
    --format '{{.HostConfig.ReadonlyRootfs}}')" = "true"

echo "RUNTIME SECURITY: PASS"

echo
echo "=== DATABASE VERSION ==="

sql -Atc "SHOW server_version"

echo
echo "=== AUTHENTICATION POLICY ==="

test "$(sql -Atc 'SHOW password_encryption')" \
    = "scram-sha-256"

test "$(sql -Atc "
    SELECT count(*) > 0
        AND bool_and(auth_method = 'scram-sha-256')
    FROM pg_hba_file_rules
    WHERE type LIKE 'host%';
")" = "t"

if docker exec \
    -e PGPASSWORD=invalid-test-password \
    "$CONTAINER" \
    psql -X -w \
        -h 127.0.0.1 \
        -U lab_admin \
        -d lab_validation \
        -c "SELECT 1" > "$WORK_DIR/auth-result" 2>&1
then
    echo "INVALID PASSWORD REJECTION: FAIL"
    exit 1
fi

grep -q "password authentication failed" "$WORK_DIR/auth-result"

echo "AUTHENTICATION: PASS"

echo
echo "=== SQL TRANSACTION VALIDATION ==="

sql <<'SQL'
CREATE TABLE persistence_test (
    id INTEGER PRIMARY KEY,
    value TEXT NOT NULL
);

BEGIN;
INSERT INTO persistence_test VALUES (1, 'committed');
COMMIT;

BEGIN;
INSERT INTO persistence_test VALUES (2, 'rolled-back');
ROLLBACK;
SQL

test "$(sql -Atc \
    'SELECT count(*) FROM persistence_test')" = "1"

test "$(sql -Atc \
    'SELECT value FROM persistence_test WHERE id = 1')" \
    = "committed"

test "$(sql -Atc \
    'SELECT count(*) FROM persistence_test WHERE id = 2')" \
    = "0"

echo "TRANSACTION COMMIT AND ROLLBACK: PASS"

echo
echo "=== GRACEFUL SHUTDOWN ==="

docker stop --time 30 "$CONTAINER" >/dev/null

test "$(docker inspect "$CONTAINER" \
    --format '{{.State.ExitCode}}')" = "0"

docker rm -v "$CONTAINER" >/dev/null

echo "GRACEFUL SHUTDOWN: PASS"

echo
echo "=== CONTAINER RECREATION ==="

start_database
wait_database

test "$(sql -Atc \
    'SELECT value FROM persistence_test WHERE id = 1')" \
    = "committed"

test "$(sql -Atc \
    'SELECT count(*) FROM persistence_test')" \
    = "1"

echo "DATA PERSISTENCE: PASS"

docker stop --time 30 "$CONTAINER" >/dev/null

test "$(docker inspect "$CONTAINER" \
    --format '{{.State.ExitCode}}')" = "0"

echo
echo "LIVE POSTGRESQL VALIDATION: PASS"
