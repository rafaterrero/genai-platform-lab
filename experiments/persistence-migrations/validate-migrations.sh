#!/usr/bin/env bash

set -euo pipefail
umask 077

ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"

VALIDATE_DELIVERY=0

case "${1:-}" in
    "") VALIDATE_REPOSITORY=0 ;;
    --repository) VALIDATE_REPOSITORY=1 ;;
    --delivery-repository)
        VALIDATE_REPOSITORY=1
        VALIDATE_DELIVERY=1
        ;;
    *) echo "Unsupported validation option" >&2; exit 2 ;;
esac

PG_IMAGE="sha256:38bc685e0dbcfe1021bf37d92cf0a803b19543515992f8c633c5aee5eaf91193"
API_IMAGE="sha256:154145b48d0fb97e13748fe9e3f93a8afeba4e91f6300e4ccbf75e682e587d88"

docker image inspect "$PG_IMAGE" >/dev/null
docker image inspect "$API_IMAGE" >/dev/null

WORK="$(mktemp -d)"
SUFFIX="${WORK##*.}"

DB="genai-migration-test-$SUFFIX"
NETWORK="genai-migration-network-$SUFFIX"
VOLUME="genai-migration-data-$SUFFIX"

cleanup() {
    docker stop --timeout 30 "$DB" >/dev/null 2>&1 || true
    docker rm -f -v "$DB" >/dev/null 2>&1 || true
    docker volume rm "$VOLUME" >/dev/null 2>&1 || true
    docker network rm "$NETWORK" >/dev/null 2>&1 || true
    rm -rf "$WORK"
}

trap cleanup EXIT

echo "=== TEMPORARY DATABASE ENVIRONMENT ==="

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
    --user 70:70 \
    --read-only \
    --cap-drop ALL \
    --security-opt no-new-privileges:true \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,mode=1777 \
    --tmpfs /var/run/postgresql:rw,noexec,nosuid,nodev,uid=70,gid=70,mode=3775 \
    --mount "type=volume,source=$VOLUME,target=/var/lib/postgresql/data" \
    --mount "type=bind,source=$WORK/admin-password,target=/run/secrets/password,readonly" \
    --env POSTGRES_USER=lab_admin \
    --env POSTGRES_DB=genai_platform \
    --env POSTGRES_PASSWORD_FILE=/run/secrets/password \
    --env POSTGRES_HOST_AUTH_METHOD=scram-sha-256 \
    --env 'POSTGRES_INITDB_ARGS=--auth-local=scram-sha-256 --auth-host=scram-sha-256' \
    "$PG_IMAGE" >/dev/null

admin_sql() {
    docker exec -i "$DB" /bin/sh -ec '
        export PGPASSWORD="$(cat /run/secrets/password)"

        exec psql -X -w -v ON_ERROR_STOP=1 \
            -h 127.0.0.1 \
            -U lab_admin \
            -d genai_platform "$@"
    ' sh "$@"
}

READY=0

for attempt in $(seq 1 60); do
    if admin_sql -Atc 'SELECT 1' >/dev/null 2>&1; then
        READY=1
        break
    fi

    sleep 1
done

test "$READY" = "1"

echo "TEMPORARY DATABASE: PASS"

echo "=== BOOTSTRAP DATABASE ROLES ==="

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
        --env PYTHONPATH=/work/src \
        --env PYTHONDONTWRITEBYTECODE=1 \
        --env GENAI_DB_MIGRATION_PASSWORD_FILE=/run/secrets/password \
        --env GENAI_DB_HOST=postgres \
        --workdir /work \
        --entrypoint python \
        "$API_IMAGE" "$@"
}

echo "=== INITIAL ALEMBIC UPGRADE ==="

client migrator -m alembic upgrade head
client migrator -m alembic current

test "$(admin_sql -Atc \
    'SELECT version_num FROM genai.alembic_version')" \
    = "0002_generation_deliveries"

echo "ALEMBIC UPGRADE: PASS"

echo "=== SCHEMA DRIFT VALIDATION ==="

client migrator -m alembic check

echo "SCHEMA DRIFT CHECK: PASS"

echo "=== RUNTIME AUTHORIZATION AND INTEGRITY ==="

client runtime - <<'PYTHON'
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import sqlalchemy as sa

from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

from genai_platform.infrastructure.persistence.models import GenerationRow

url = URL.create(
    "postgresql+psycopg",
    username="genai_runtime",
    password=Path("/run/secrets/password").read_text().strip(),
    host="postgres",
    database="genai_platform",
)

engine = sa.create_engine(
    url,
    poolclass=NullPool,
    hide_parameters=True,
    connect_args={"connect_timeout": 5},
)

table = GenerationRow.__table__

values = {
    "generation_id": uuid4(),
    "product_id": "synthetic-product",
    "description": "A synthetic product description.",
    "generation_fingerprint": "a" * 64,
    "provider_name": "synthetic-provider",
    "model_profile": "retail-fast",
    "model_id": "synthetic-model",
    "serving_id": "synthetic-serving-id",
    "prompt_version": "1.0.0",
    "prompt_fingerprint": "b" * 64,
    "prompt_builder_version": "1.0.0",
    "policy_version": "1.0.0",
    "temperature": 0.0,
    "max_tokens": 512,
    "seed": 42,
    "finish_reason": "stop",
    "input_tokens": 275,
    "output_tokens": 34,
    "inference_latency_ms": 380.0,
    "generation_latency_ms": 390.0,
    "created_at": datetime.now(timezone.utc),
}


def expect_error(label, statement, expected):
    try:
        with engine.begin() as connection:
            connection.execute(statement)
    except DBAPIError as exc:
        actual = getattr(exc.orig, "sqlstate", None)
        assert actual == expected, (label, actual, expected)
        print(f"{label}: PASS ({actual})")
    else:
        raise AssertionError(f"{label}: unexpectedly succeeded")


try:
    with engine.begin() as connection:
        connection.execute(sa.insert(table).values(**values))

        second = dict(values)
        second["generation_id"] = uuid4()

        connection.execute(sa.insert(table).values(**second))

    print("RUNTIME INSERT: PASS")
    print("NON-UNIQUE FINGERPRINT: PASS")

    with engine.connect() as connection:
        count = connection.scalar(
            sa.select(sa.func.count()).select_from(table)
        )

        assert count == 2

    print("RUNTIME SELECT: PASS")

    expect_error(
        "DUPLICATE PRIMARY KEY REJECTION",
        sa.insert(table).values(**values),
        "23505",
    )

    invalid = dict(values)
    invalid["generation_id"] = uuid4()
    invalid["generation_fingerprint"] = "invalid"

    expect_error(
        "INVALID FINGERPRINT REJECTION",
        sa.insert(table).values(**invalid),
        "23514",
    )

    invalid = dict(values)
    invalid["generation_id"] = uuid4()
    invalid["verified_revision"] = "unverified"

    expect_error(
        "INCOMPLETE REVISION EVIDENCE REJECTION",
        sa.insert(table).values(**invalid),
        "23514",
    )

    expect_error(
        "RUNTIME UPDATE REJECTION",
        sa.update(table).values(description="Modified"),
        "42501",
    )

    expect_error(
        "RUNTIME DELETE REJECTION",
        sa.delete(table),
        "42501",
    )

    expect_error(
        "RUNTIME DDL REJECTION",
        sa.text("CREATE TABLE genai.unauthorized (id integer)"),
        "42501",
    )

    expect_error(
        "ALEMBIC METADATA READ REJECTION",
        sa.text("SELECT * FROM genai.alembic_version"),
        "42501",
    )

    expect_error(
        "ALEMBIC METADATA WRITE REJECTION",
        sa.text("DELETE FROM genai.alembic_version"),
        "42501",
    )

    with engine.connect() as connection:
        count = connection.scalar(
            sa.select(sa.func.count()).select_from(table)
        )

        assert count == 2

    print("DATA INTEGRITY AFTER REJECTED OPERATIONS: PASS")

finally:
    engine.dispose()

print("TABLE AUTHORIZATION AND INTEGRITY: PASS")
PYTHON

if [ "$VALIDATE_REPOSITORY" = "1" ]; then
    echo "=== ASYNC REPOSITORY VALIDATION ==="

    client runtime - < \
        "$ROOT/experiments/persistence-repository/validate-repository.py"
fi

if [ "$VALIDATE_DELIVERY" = "1" ]; then
    echo "=== ASYNC DELIVERY REPOSITORY VALIDATION ==="

    client runtime - < \
        "$ROOT/experiments/persistence-migrations/validate-delivery-repository.py"
fi

echo "=== ALEMBIC DOWNGRADE ==="

client migrator -m alembic downgrade base

test "$(admin_sql -Atc \
    "SELECT to_regclass('genai.generations') IS NULL")" = "t"

test "$(admin_sql -Atc \
    "SELECT to_regclass('genai.generation_deliveries') IS NULL")" = "t"

echo "ALEMBIC DOWNGRADE: PASS"

echo "=== ALEMBIC RE-UPGRADE ==="

client migrator -m alembic upgrade head
client migrator -m alembic check

test "$(admin_sql -Atc \
    'SELECT count(*) FROM genai.generations')" = "0"

test "$(admin_sql -Atc \
    'SELECT version_num FROM genai.alembic_version')" \
    = "0002_generation_deliveries"

test "$(admin_sql -Atc \
    'SELECT count(*) FROM genai.generation_deliveries')" = "0"

echo "ALEMBIC RE-UPGRADE: PASS"

echo "LIVE MIGRATION VALIDATION: PASS"
