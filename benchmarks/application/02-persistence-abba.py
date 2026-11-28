"""Measure persistence overhead using an ABBA experimental design."""

import argparse
import asyncio
import json
import math
import runpy
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import httpx

ROOT = Path(__file__).resolve().parents[2]

baseline = runpy.run_path(str(ROOT / "benchmarks/application/01-async-baseline.py"))

make_payload = baseline["make_payload"]
metrics_snapshot = baseline["metrics_snapshot"]
summarize = baseline["summarize"]
write_csv = baseline["write_csv"]
latency_summary = baseline["latency_summary"]

ENDPOINTS = {
    "A": "http://127.0.0.1:18002",
    "B": "http://127.0.0.1:18001",
}

SEQUENCE = ("A", "B", "B", "A")


def database_snapshot():
    """Read committed identifiers and relation size independently."""

    sql = """
    SELECT json_build_object(
        'records',
        COALESCE(
            json_object_agg(generation_id::text, product_id),
            '{}'::json
        ),
        'relation_bytes',
        pg_total_relation_size('genai.generations')
    )
    FROM genai.generations;
    """

    result = subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            "genai-lab-postgres-1",
            "/bin/sh",
            "-ec",
            """
            export PGPASSWORD="$(cat /run/secrets/postgres_admin_password)"

            exec psql -X -w -At -v ON_ERROR_STOP=1 \
                -h 127.0.0.1 \
                -U lab_admin \
                -d genai_platform
            """,
        ],
        input=sql,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )

    return json.loads(result.stdout)


async def generate(client, payload, index):
    started = time.perf_counter()

    row = {
        "request_index": index,
        "product_id": payload["product_id"],
        "generation_id": "",
        "status": 0,
        "success": False,
        "http_ms": None,
        "generation_ms": None,
        "input_tokens": None,
        "output_tokens": None,
        "cache_status": "",
        "error": "",
    }

    try:
        response = await client.post(
            "/v1/descriptions/generate",
            json=payload,
        )

        row["status"] = response.status_code

        if response.status_code != 200:
            row["error"] = f"HTTP_{response.status_code}"
            return row

        body = response.json()
        metadata = body["metadata"]

        row.update(
            {
                "generation_id": str(UUID(body["generation_id"])),
                "generation_ms": float(metadata["latency_ms"]),
                "input_tokens": metadata["input_tokens"],
                "output_tokens": metadata["output_tokens"],
                "cache_status": metadata["cache_status"],
            }
        )

        row["success"] = (
            body["product_id"] == payload["product_id"]
            and bool(body["description"].strip())
            and metadata["model"] == "Qwen/Qwen3.5-4B"
            and row["cache_status"] == "DISABLED"
            and math.isfinite(row["generation_ms"])
            and row["generation_ms"] >= 0
            and type(row["input_tokens"]) is int
            and type(row["output_tokens"]) is int
            and row["input_tokens"] >= 0
            and row["output_tokens"] >= 0
        )

        if not row["success"]:
            row["error"] = "INVALID_RESPONSE"

    except httpx.HTTPError as error:
        row["error"] = type(error).__name__

    except (ValueError, KeyError, TypeError, AttributeError):
        row["error"] = "INVALID_RESPONSE"

    finally:
        row["http_ms"] = (time.perf_counter() - started) * 1000

    return row


async def run_requests(client, workload, count, concurrency, offset):
    queue = asyncio.Queue()

    for index in range(count):
        queue.put_nowait(offset + index)

    rows = []

    async def worker():
        while True:
            try:
                index = queue.get_nowait()
            except asyncio.QueueEmpty:
                return

            rows.append(
                await generate(
                    client,
                    make_payload(workload, index),
                    index,
                )
            )

    started = time.perf_counter()

    await asyncio.gather(*(worker() for _ in range(concurrency)))

    duration = time.perf_counter() - started

    return sorted(rows, key=lambda row: row["request_index"]), duration


def reconcile(condition, rows, before, after):
    """Reconcile every successful UUID, including warmup."""

    successful = [row for row in rows if row["success"]]

    expected = {row["generation_id"]: row["product_id"] for row in successful}

    original = before["records"]
    current = after["records"]

    inserted = {key: value for key, value in current.items() if key not in original}

    preserved = all(current.get(key) == value for key, value in original.items())

    unique = len(expected) == len(successful)
    fresh = not (set(expected) & set(original))

    expected_writes = expected if condition == "B" else {}

    return {
        "expected_writes": len(expected_writes),
        "actual_writes": len(inserted),
        "missing_uuids": sorted(set(expected_writes) - set(inserted)),
        "unexpected_uuids": sorted(set(inserted) - set(expected_writes)),
        "inserted_records": inserted,
        "previous_records_preserved": preserved,
        "unique_response_uuids": unique,
        "fresh_response_uuids": fresh,
        "relation_bytes_before": before["relation_bytes"],
        "relation_bytes_after": after["relation_bytes"],
        "relation_growth_bytes": (after["relation_bytes"] - before["relation_bytes"]),
        "reconciliation": (
            preserved and unique and fresh and inserted == expected_writes
        ),
    }


async def benchmark(args):
    directory = args.output / "requests"
    directory.mkdir(parents=True, exist_ok=False)

    summaries = []

    initial = database_snapshot()
    seen = set(initial["records"])

    for workload in args.workload:
        for concurrency in args.concurrency:
            for repetition, condition in enumerate(SEQUENCE, start=1):
                label = f"{workload}-c{concurrency}-r{repetition}-{condition}"

                print(f"\n=== {label.upper()} ===", flush=True)

                db_before = database_snapshot()

                limits = httpx.Limits(
                    max_connections=concurrency,
                    max_keepalive_connections=concurrency,
                )

                async with httpx.AsyncClient(
                    base_url=ENDPOINTS[condition],
                    limits=limits,
                    timeout=105,
                    trust_env=False,
                ) as client:
                    ready = await client.get("/health/ready")
                    ready.raise_for_status()

                    warmup, _ = await run_requests(
                        client,
                        workload,
                        args.warmup,
                        concurrency,
                        0,
                    )

                    write_csv(
                        directory / f"{label}-warmup.csv",
                        warmup,
                    )

                    if not all(row["success"] for row in warmup):
                        raise RuntimeError(f"Warmup failed: {label}")

                    await asyncio.sleep(2)

                    before = metrics_snapshot()
                    started_at = datetime.now(UTC).isoformat()

                    rows, duration = await run_requests(
                        client,
                        workload,
                        args.requests,
                        concurrency,
                        args.warmup,
                    )

                    finished_at = datetime.now(UTC).isoformat()

                    write_csv(
                        directory / f"{label}.csv",
                        rows,
                    )

                    await asyncio.sleep(2)

                    after = metrics_snapshot()

                db_after = database_snapshot()

                database = reconcile(
                    condition,
                    warmup + rows,
                    db_before,
                    db_after,
                )

                uuids = {
                    row["generation_id"] for row in warmup + rows if row["success"]
                }

                all_uuids_fresh = not (uuids & seen)
                seen.update(uuids)

                summary = summarize(rows, duration, before, after)

                counters = summary["vllm_counter_deltas"]

                inference_reconciled = all(
                    (
                        summary["successful"]
                        == counters.get("vllm:request_success_total"),
                        summary["input_tokens"]
                        == counters.get("vllm:prompt_tokens_total"),
                        summary["output_tokens"]
                        == counters.get("vllm:generation_tokens_total"),
                    )
                )

                summary.update(
                    {
                        "condition": condition,
                        "repetition": repetition,
                        "workload": workload,
                        "concurrency": concurrency,
                        "warmup_requests": len(warmup),
                        "started_at_utc": started_at,
                        "finished_at_utc": finished_at,
                        "database": database,
                        "inference_reconciled": inference_reconciled,
                        "all_uuids_fresh": all_uuids_fresh,
                        "remaining_http_overhead_ms": latency_summary(
                            [
                                row["http_ms"] - row["generation_ms"]
                                for row in rows
                                if row["success"]
                            ]
                        ),
                    }
                )

                summaries.append(summary)

                (args.output / "summary.json").write_text(
                    json.dumps(
                        summaries,
                        indent=2,
                        allow_nan=False,
                    )
                    + "\n",
                    encoding="utf-8",
                )

                print(
                    "Successful:",
                    summary["successful"],
                    "/",
                    args.requests,
                )

                print(
                    "Throughput:",
                    round(summary["requests_per_second"], 3),
                    "req/s",
                )

                print(
                    "HTTP P95:",
                    summary["http_latency_ms"]["p95"],
                    "ms",
                )

                print(
                    "Database writes:",
                    database["actual_writes"],
                    "/",
                    database["expected_writes"],
                )

                print(
                    "Database reconciliation:",
                    database["reconciliation"],
                )

                valid = (
                    summary["failed"] == 0
                    and database["reconciliation"]
                    and inference_reconciled
                    and all_uuids_fresh
                )

                if not valid:
                    raise RuntimeError(f"Scenario validation failed: {label}")

    final = database_snapshot()

    expected_total = sum(item["database"]["expected_writes"] for item in summaries)

    actual_total = len(final["records"]) - len(initial["records"])

    assert actual_total == expected_total

    print("\n=== FINAL RECONCILIATION ===")

    print("Measured requests:", sum(item["requests"] for item in summaries))

    print("Warmup requests:", sum(item["warmup_requests"] for item in summaries))

    print("Expected database writes:", expected_total)
    print("Actual database writes:", actual_total)

    print(
        "Database relation growth:",
        final["relation_bytes"] - initial["relation_bytes"],
        "bytes",
    )

    print("DATABASE RECONCILIATION: PASS")
    print("ABBA BENCHMARK: PASS")


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--concurrency",
        nargs="+",
        type=int,
        default=[1, 2, 4, 8, 16],
    )
    parser.add_argument(
        "--workload",
        nargs="+",
        choices=("repeated", "unique"),
        default=["repeated", "unique"],
    )
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--warmup", type=int, default=32)
    parser.add_argument("--output", type=Path, required=True)

    args = parser.parse_args()

    if (
        args.requests < 1
        or args.warmup < 1
        or any(c < 1 for c in args.concurrency)
        or len(set(args.concurrency)) != len(args.concurrency)
        or len(set(args.workload)) != len(args.workload)
    ):
        parser.error("Invalid benchmark parameters")

    asyncio.run(benchmark(args))


if __name__ == "__main__":
    main()
