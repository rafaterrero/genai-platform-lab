"""EXP-026: remaining TTL and paired cache-path performance."""

import asyncio
import json
import math
import runpy
import subprocess
import time
from collections import Counter
from pathlib import Path
from statistics import median
from uuid import uuid4

import httpx

helpers = runpy.run_path("experiments/l2-cache/validate-l2.py")
snapshot = helpers["snapshot"]
metrics = helpers["metrics"]
make_payload = helpers["make_payload"]
identity = helpers["identity"]

RUN = uuid4().hex[:12]
RESULT = Path.home() / "genai-lab-results" / f"exp-026-{RUN}"
RESULT.mkdir(parents=True, exist_ok=False)

responses = []
runs = []
issues = []


def payload(key, stage):
    data = make_payload("repeated", 0)
    data["product_id"] = f"l2-{RUN}-{key}-{stage}"
    data["attributes"]["collection"] = f"{RUN}-{key}"
    return data


async def request(client, port, data):
    started = time.perf_counter()

    response = await client.post(
        f"http://127.0.0.1:{port}/v2/descriptions/generate",
        json=data,
    )

    elapsed = (time.perf_counter() - started) * 1000

    response.raise_for_status()
    body = response.json()

    assert body["product_id"] == data["product_id"]
    responses.append(body)

    return body, elapsed


async def validate_ttl(client):
    data = payload("ttl", "original")

    original, _ = await request(client, 18002, data)

    assert original["metadata"]["cache_status"] == "MISS"

    subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            "genai-l2-a-api-1",
            "python",
            "-c",
            Path("experiments/l2-cache/shorten-ttl.py").read_text(),
        ],
        input=json.dumps(data),
        text=True,
        check=True,
        timeout=15,
    )

    promoted, _ = await request(client, 18003, payload("ttl", "promoted"))

    assert promoted["metadata"]["cache_status"] == "L2_HIT"
    assert promoted["generation_id"] == original["generation_id"]

    await asyncio.sleep(6)

    expired, _ = await request(client, 18003, payload("ttl", "expired"))

    assert expired["metadata"]["cache_status"] == "MISS"
    assert expired["generation_id"] != original["generation_id"]

    print("REAL REMAINING TTL PROMOTION: PASS")


async def batch(client, port, keys, stage, concurrency):
    semaphore = asyncio.Semaphore(concurrency)

    async def worker(key):
        async with semaphore:
            return await request(client, port, payload(key, stage))

    started = time.perf_counter()

    items = await asyncio.gather(*(worker(key) for key in keys))

    duration = time.perf_counter() - started
    bodies = [body for body, _ in items]
    latencies = sorted(latency for _, latency in items)

    statuses = Counter(body["metadata"]["cache_status"] for body in bodies)

    record = {
        "stage": stage,
        "concurrency": concurrency,
        "requests": len(keys),
        "requests_per_second": len(keys) / duration,
        "p50_ms": median(latencies),
        "p95_ms": latencies[math.ceil(len(keys) * 0.95) - 1],
        "statuses": dict(statuses),
        "latencies_ms": latencies,
    }

    runs.append(record)

    print(
        f"{stage:6s} C={concurrency:2d} "
        f"RPS={record['requests_per_second']:8.3f} "
        f"P95={record['p95_ms']:8.3f} ms "
        f"{dict(statuses)}"
    )

    return bodies


async def main():
    initial = identity()
    before = snapshot()
    initial_metrics = metrics()

    async with httpx.AsyncClient(timeout=120, trust_env=False) as client:
        await validate_ttl(client)

        for repetition in range(2):
            origin, consumer = (18002, 18003) if repetition == 0 else (18003, 18002)

            for concurrency in (1, 16):
                count = 16 if concurrency == 1 else 32

                keys = [f"{repetition}-{concurrency}-{index}" for index in range(count)]

                cold = await batch(client, origin, keys, "MISS", concurrency)
                shared = await batch(client, consumer, keys, "L2_HIT", concurrency)
                local = await batch(client, consumer, keys, "L1_HIT", concurrency)

                for stage, bodies in (
                    ("MISS", cold),
                    ("L2_HIT", shared),
                    ("L1_HIT", local),
                ):
                    if any(b["metadata"]["cache_status"] != stage for b in bodies):
                        issues.append(
                            f"Unexpected cache status: {stage}, C={concurrency}"
                        )

                for a, b, c in zip(cold, shared, local, strict=True):
                    if not (
                        a["generation_id"] == b["generation_id"] == c["generation_id"]
                    ):
                        issues.append("Cross-replica identity mismatch")

    await asyncio.sleep(2)

    after = snapshot()
    final_metrics = metrics()

    generations = {b["generation_id"] for b in responses}
    deliveries = {b["delivery_id"] for b in responses}

    assert len(deliveries) == len(responses)

    for table, expected in (
        ("generations", generations),
        ("deliveries", deliveries),
    ):
        assert set(after[table]) - set(before[table]) == expected
        assert all(after[table].get(k) == v for k, v in before[table].items())

    for body in responses:
        delivery = after["deliveries"][body["delivery_id"]]
        generation = after["generations"][body["generation_id"]]
        meta = body["metadata"]

        assert delivery["product_id"] == body["product_id"]
        assert delivery["generation_id"] == body["generation_id"]
        assert delivery["cache_status"] == meta["cache_status"]
        assert generation["description"] == body["description"]
        assert generation["generation_fingerprint"] == (meta["generation_fingerprint"])

    expected_metrics = {
        "vllm:request_success_total": len(generations),
        "vllm:prompt_tokens_total": sum(
            b["metadata"]["input_tokens"] for b in responses
        ),
        "vllm:generation_tokens_total": sum(
            b["metadata"]["output_tokens"] for b in responses
        ),
    }

    for key, value in expected_metrics.items():
        assert final_metrics[key] - initial_metrics[key] == value

    assert identity() == initial

    summary = {
        "requests": len(responses),
        "actual_inferences": len(generations),
        "new_deliveries": len(deliveries),
        "total_generations": len(after["generations"]),
        "total_deliveries": len(after["deliveries"]),
        "issues": dict(Counter(issues)),
    }

    for name, data in (
        ("summary.json", summary),
        ("runs.json", runs),
    ):
        (RESULT / name).write_text(json.dumps(data, indent=2) + "\n")

    print(json.dumps(summary, indent=2))
    print("VLLM RECONCILIATION: PASS")
    print("DATABASE RECONCILIATION: PASS")
    print("ALL CONTAINERS UNCHANGED: PASS")
    print(f"Results: {RESULT}")

    assert not issues, dict(Counter(issues))

    print("EXP-026 L2 VALIDATION: PASS")


if __name__ == "__main__":
    asyncio.run(main())
