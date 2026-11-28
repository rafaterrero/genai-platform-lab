"""EXP-024: matched ABBA comparison of V2 with and without L1."""

import asyncio
import json
import math
import runpy
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path
from statistics import median
from uuid import uuid4

import httpx

validation = runpy.run_path("experiments/l1-cache/validate-l1.py")

database_snapshot = validation["database_snapshot"]
metrics_snapshot = validation["metrics_snapshot"]
make_payload = validation["make_payload"]

RUN_ID = uuid4().hex[:12]
BASE_URL = "http://127.0.0.1:18002"

DC = [
    "docker",
    "compose",
    "-p",
    "genai-l1-candidate",
    "-f",
    "experiments/persistence-integration/compose.candidate.yaml",
    "-f",
    "experiments/l1-cache/compose.candidate.yaml",
]

PERMANENT = [
    "genai-lab-api-1",
    "genai-lab-inference-1",
    "genai-lab-postgres-1",
]

RESULT = Path.home() / "genai-lab-results" / f"exp-024-{RUN_ID}"
RESULT.mkdir(parents=True, exist_ok=False)

runs = []
responses = []


def container_identity():
    return subprocess.check_output(
        [
            "docker",
            "inspect",
            "--format",
            "{{.Id}} {{.State.StartedAt}}",
            *PERMANENT,
        ],
        text=True,
    )


def configure(enabled, override):
    command = list(DC)

    if not enabled:
        command.extend(["-f", str(override)])

    subprocess.run(
        [
            *command,
            "up",
            "-d",
            "--no-deps",
            "--no-build",
            "--force-recreate",
            "--wait",
            "--wait-timeout",
            "120",
            "api",
        ],
        check=True,
    )

    env = json.loads(
        subprocess.check_output(
            [
                "docker",
                "inspect",
                "genai-l1-candidate-api-1",
                "--format",
                "{{json .Config.Env}}",
            ],
            text=True,
        )
    )

    expected = f"GENAI_L1_CACHE_ENABLED={str(enabled).lower()}"
    assert expected in env

    response = httpx.get(
        f"{BASE_URL}/health/ready",
        timeout=10,
        trust_env=False,
    )

    response.raise_for_status()
    assert response.json()["status"] == "ready"


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[math.ceil(len(ordered) * fraction) - 1]


async def workload(client, phase, mode, concurrency, indexes):
    indexes = iter(indexes)
    completed = []

    async def worker():
        for index in indexes:
            payload = make_payload("repeated", 0)

            payload["product_id"] = (
                f"bench-{RUN_ID}-{phase}-{mode}-{concurrency}-{index}"
            )

            payload["attributes"] = {
                **payload["attributes"],
                "collection": f"bench-{RUN_ID}-{mode}-{concurrency}",
                "length_cm": (
                    19.0 if mode == "repeated" else round(19.0 + index / 100, 2)
                ),
            }

            started = time.perf_counter()

            response = await client.post(
                "/v2/descriptions/generate",
                json=payload,
            )

            latency = (time.perf_counter() - started) * 1000

            response.raise_for_status()
            body = response.json()

            assert body["product_id"] == payload["product_id"]

            completed.append((body, latency))

    started = time.perf_counter()

    await asyncio.gather(*(worker() for _ in range(concurrency)))

    duration = time.perf_counter() - started

    return completed, duration


async def run_case(phase, enabled, mode, concurrency):
    count = 32 if concurrency == 1 else 64

    async with httpx.AsyncClient(
        base_url=BASE_URL,
        timeout=120,
        trust_env=False,
    ) as client:
        warmup, _ = await workload(client, phase, mode, concurrency, range(16))

        measured, duration = await workload(
            client, phase, mode, concurrency, range(16, 16 + count)
        )

    all_bodies = [body for body, _ in [*warmup, *measured]]
    bodies = [body for body, _ in measured]
    latencies = [latency for _, latency in measured]

    responses.extend(all_bodies)

    statuses = Counter(body["metadata"]["cache_status"] for body in bodies)

    expected_status = (
        "DISABLED" if not enabled else "L1_HIT" if mode == "repeated" else "MISS"
    )

    assert statuses == {expected_status: count}, statuses

    if enabled and mode == "repeated":
        assert len({b["generation_id"] for b in all_bodies}) == 1
        assert all(
            b["metadata"]["input_tokens"] == 0 and b["metadata"]["output_tokens"] == 0
            for b in bodies
        )
    else:
        assert len({b["generation_id"] for b in all_bodies}) == len(all_bodies)

    record = {
        "phase": phase,
        "l1_enabled": enabled,
        "workload": mode,
        "concurrency": concurrency,
        "requests": count,
        "duration_seconds": duration,
        "requests_per_second": count / duration,
        "p50_ms": median(latencies),
        "p95_ms": percentile(latencies, 0.95),
        "max_ms": max(latencies),
        "statuses": dict(statuses),
        "latencies_ms": latencies,
    }

    runs.append(record)

    (RESULT / "runs.json").write_text(json.dumps(runs, indent=2) + "\n")

    print(
        f"{phase:2s} {mode:8s} C={concurrency:2d} "
        f"RPS={record['requests_per_second']:8.3f} "
        f"P95={record['p95_ms']:8.3f} ms "
        f"{dict(statuses)}",
        flush=True,
    )


def aggregate(enabled, mode, concurrency):
    selected = [
        row
        for row in runs
        if row["l1_enabled"] == enabled
        and row["workload"] == mode
        and row["concurrency"] == concurrency
    ]

    samples = [value for row in selected for value in row["latencies_ms"]]

    return {
        "requests_per_second": (
            sum(row["requests"] for row in selected)
            / sum(row["duration_seconds"] for row in selected)
        ),
        "p50_ms": median(samples),
        "p95_ms": percentile(samples, 0.95),
    }


async def main():
    before_containers = container_identity()
    before = database_snapshot()
    metrics_before = metrics_snapshot()

    with tempfile.TemporaryDirectory() as directory:
        override = Path(directory) / "cache-disabled.yaml"

        override.write_text(
            "services:\n"
            "  api:\n"
            "    environment:\n"
            '      GENAI_L1_CACHE_ENABLED: "false"\n'
        )

        print("=== MATCHED ABBA BENCHMARK ===", flush=True)

        for phase, enabled in (
            ("A1", False),
            ("B1", True),
            ("B2", True),
            ("A2", False),
        ):
            configure(enabled, override)

            for mode in ("repeated", "unique"):
                for concurrency in (1, 16):
                    await run_case(phase, enabled, mode, concurrency)

        # Restore the candidate with caching enabled.
        configure(True, override)

    await asyncio.sleep(2)

    metrics_after = metrics_snapshot()
    after = database_snapshot()

    generation_ids = {b["generation_id"] for b in responses}
    delivery_ids = {b["delivery_id"] for b in responses}

    assert len(delivery_ids) == len(responses)

    for table, expected in (
        ("generations", generation_ids),
        ("deliveries", delivery_ids),
    ):
        original = before[table]
        current = after[table]

        assert set(current) - set(original) == expected
        assert all(current.get(key) == value for key, value in original.items())

    for body in responses:
        delivery = after["deliveries"][body["delivery_id"]]

        assert delivery["product_id"] == body["product_id"]
        assert delivery["generation_id"] == body["generation_id"]
        assert delivery["cache_status"] == body["metadata"]["cache_status"]

    expected_metrics = {
        "vllm:request_success_total": len(generation_ids),
        "vllm:prompt_tokens_total": sum(
            b["metadata"]["input_tokens"] for b in responses
        ),
        "vllm:generation_tokens_total": sum(
            b["metadata"]["output_tokens"] for b in responses
        ),
    }

    for metric, expected in expected_metrics.items():
        assert metrics_after[metric] - metrics_before[metric] == expected, metric

    assert container_identity() == before_containers

    comparisons = []

    print("\n=== AGGREGATED RESULTS ===")

    for mode in ("repeated", "unique"):
        for concurrency in (1, 16):
            a = aggregate(False, mode, concurrency)
            b = aggregate(True, mode, concurrency)

            row = {
                "workload": mode,
                "concurrency": concurrency,
                "without_l1": a,
                "with_l1": b,
                "throughput_multiplier": (
                    b["requests_per_second"] / a["requests_per_second"]
                ),
                "p95_reduction_percent": (1 - b["p95_ms"] / a["p95_ms"]) * 100,
            }

            comparisons.append(row)

    summary = {
        "measured_requests": sum(row["requests"] for row in runs),
        "total_requests_including_warmup": len(responses),
        "actual_inferences": len(generation_ids),
        "new_generations": len(generation_ids),
        "new_deliveries": len(delivery_ids),
        "total_generations": len(after["generations"]),
        "total_deliveries": len(after["deliveries"]),
        "comparisons": comparisons,
    }

    (RESULT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")

    print(json.dumps(summary, indent=2))

    print("VLLM RECONCILIATION: PASS")
    print("DATABASE RECONCILIATION: PASS")
    print("HISTORICAL DATA PRESERVATION: PASS")
    print("PERMANENT CONTAINERS UNCHANGED: PASS")
    print("L1 CANDIDATE RESTORED: PASS")
    print("EXP-024 BENCHMARK VALIDATION: PASS")
    print(f"Results: {RESULT}")


if __name__ == "__main__":
    asyncio.run(main())
