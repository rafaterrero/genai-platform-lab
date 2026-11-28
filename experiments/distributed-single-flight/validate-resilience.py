"""EXP-028: orphaned lease recovery and unique-workload scaling."""

import asyncio
import json
import math
import os
import runpy
import subprocess
import time
from pathlib import Path
from statistics import median
from uuid import uuid4

import httpx

helpers = runpy.run_path("experiments/l2-cache/validate-l2.py")
snapshot = helpers["snapshot"]
metrics = helpers["metrics"]
make_payload = helpers["make_payload"]

RESULT = Path(os.environ["EXP028_RESULT"])
RUN = uuid4().hex[:12]

CONTAINERS = [
    "genai-lab-api-1",
    "genai-lab-postgres-1",
    "genai-lab-inference-1",
    "genai-lab-cache-redis-1",
    *[f"genai-l2-{name}-api-1" for name in "abcd"],
]

LEASE_HELPER = """
import asyncio
import json
import sys
from uuid import uuid4

from genai_platform.api.schemas_v2 import ProductDescriptionRequestV2
from genai_platform.application.prompt_builder import (
    ProductDescriptionPromptBuilder,
)
from genai_platform.config import Settings
from genai_platform.domain.cache_identity import CacheContext, build_cache_key
from genai_platform.infrastructure.caching.redis_cache import create_redis_cache
from genai_platform.infrastructure.inference.factory import (
    create_inference_provider,
)
from genai_platform.infrastructure.inference.http_client import (
    create_inference_client,
)

async def main():
    data = json.load(sys.stdin)
    config = Settings()
    payload = ProductDescriptionRequestV2(**data["payload"])
    builder = ProductDescriptionPromptBuilder(
        policy=config.model_profile().policy
    )

    async with create_inference_client(config) as client:
        provider = create_inference_provider(client, config)
        prepared = provider.prepare(builder.build(payload))

    key = build_cache_key(
        prepared,
        context=CacheContext(
            authorization_scope=config.cache_authorization_scope,
            persistence_enabled=config.persistence_enabled,
            persistence_namespace=config.cache_persistence_namespace,
        ),
        deployment_reuse_authorized=True,
    )

    assert key is not None

    cache = create_redis_cache(config)

    try:
        assert await cache.try_acquire(
            key, uuid4().hex, data["ttl_ms"]
        )
    finally:
        await cache.close()

    # Exit deliberately without releasing the lease.
    print("SYNTHETIC ORPHANED LEASE: CREATED")

asyncio.run(main())
"""


def identity():
    return subprocess.check_output(
        [
            "docker",
            "inspect",
            "--format",
            "{{.Id}} {{.State.StartedAt}}",
            *CONTAINERS,
        ],
        text=True,
    )


def payload(scenario, index):
    data = make_payload("repeated", 0)
    data["product_id"] = f"dsf-{RUN}-{scenario}-{index}"
    data["attributes"]["collection"] = f"{RUN}-{scenario}-{index}"
    return data


def orphan(data, ttl_ms):
    started = time.monotonic()

    subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            "genai-l2-a-api-1",
            "python",
            "-c",
            LEASE_HELPER,
        ],
        input=json.dumps({"payload": data, "ttl_ms": ttl_ms}),
        text=True,
        check=True,
        timeout=15,
    )

    # Refuse to test if helper startup consumed most of the lease.
    assert time.monotonic() - started < ttl_ms / 1000 - 1


async def request(client, port, data):
    return await client.post(
        f"http://127.0.0.1:{port}/v2/descriptions/generate",
        json=data,
    )


async def validate_leases(client):
    responses = []

    # Short-lived orphan: the consumer should recover within its deadline.
    data = payload("short-lease", 0)
    orphan(data, 3000)

    started = time.perf_counter()
    response = await request(client, 18003, data)
    elapsed = time.perf_counter() - started

    response.raise_for_status()
    body = response.json()

    assert body["metadata"]["cache_status"] == "MISS"
    assert body["product_id"] == data["product_id"]

    responses.append(body)

    print(f"ORPHANED LEASE RECOVERY: PASS ({elapsed:.3f}s)")

    # Longer-lived orphan: waiting must end with controlled backpressure.
    data = payload("long-lease", 0)
    orphan(data, 10000)

    leased_at = time.monotonic()
    before = snapshot()

    started = time.perf_counter()
    response = await request(client, 18003, data)
    elapsed = time.perf_counter() - started

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "GENERATION_OVERLOADED"
    assert snapshot() == before

    print(f"DISTRIBUTED WAIT DEADLINE: PASS ({elapsed:.3f}s)")
    print("REJECTED REQUEST DATABASE WRITES: ZERO")

    # Wait conservatively beyond expiration, then submit a new request.
    await asyncio.sleep(max(0, leased_at + 10.1 - time.monotonic()))

    response = await request(client, 18003, data)
    response.raise_for_status()
    body = response.json()

    assert body["metadata"]["cache_status"] == "MISS"
    responses.append(body)

    print("NEW REQUEST AFTER LEASE EXPIRATION: PASS")

    return responses


async def unique_workload(client, replicas):
    count = 64
    concurrency = replicas * 16
    semaphore = asyncio.Semaphore(concurrency)

    async def worker(index):
        async with semaphore:
            data = payload(f"unique-r{replicas}", index)
            port = 18002 + index % replicas
            started = time.perf_counter()

            response = await request(client, port, data)

            elapsed = (time.perf_counter() - started) * 1000
            response.raise_for_status()
            body = response.json()

            assert body["product_id"] == data["product_id"]
            assert body["metadata"]["cache_status"] == "MISS"

            return body, elapsed

    started = time.perf_counter()
    items = await asyncio.gather(*(worker(i) for i in range(count)))
    duration = time.perf_counter() - started

    responses = [body for body, _ in items]
    latencies = sorted(elapsed for _, elapsed in items)

    assert len({b["generation_id"] for b in responses}) == count
    assert len({b["delivery_id"] for b in responses}) == count

    result = {
        "replicas": replicas,
        "concurrency": concurrency,
        "requests": count,
        "requests_per_second": count / duration,
        "p50_ms": median(latencies),
        "p95_ms": latencies[math.ceil(count * 0.95) - 1],
        "max_ms": max(latencies),
        "latencies_ms": latencies,
    }

    (RESULT / f"unique-r{replicas}.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )

    print(
        f"UNIQUE R={replicas} C={concurrency}: "
        f"RPS={result['requests_per_second']:.3f} "
        f"P95={result['p95_ms']:.3f} ms"
    )

    return responses, result


async def main():
    initial = identity()
    before = snapshot()
    counters = metrics()

    runs = []

    async with httpx.AsyncClient(
        timeout=120,
        trust_env=False,
        limits=httpx.Limits(max_connections=64),
    ) as client:
        responses = await validate_leases(client)

        for replicas in (1, 2, 4):
            bodies, result = await unique_workload(client, replicas)
            responses.extend(bodies)
            runs.append(result)

    await asyncio.sleep(2)

    after = snapshot()
    final = metrics()

    generations = {b["generation_id"] for b in responses}
    deliveries = {b["delivery_id"] for b in responses}

    assert len(responses) == 194
    assert len(generations) == 194
    assert len(deliveries) == 194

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
        "vllm:request_success_total": 194,
        "vllm:prompt_tokens_total": sum(
            b["metadata"]["input_tokens"] for b in responses
        ),
        "vllm:generation_tokens_total": sum(
            b["metadata"]["output_tokens"] for b in responses
        ),
    }

    for metric, expected in expected_metrics.items():
        assert final[metric] - counters[metric] == expected, metric

    assert identity() == initial

    summary = {
        "successful_requests": 194,
        "controlled_rejections": 1,
        "actual_inferences": len(generations),
        "new_deliveries": len(deliveries),
        "total_generations": len(after["generations"]),
        "total_deliveries": len(after["deliveries"]),
        "unique_workloads": [
            {key: value for key, value in run.items() if key != "latencies_ms"}
            for run in runs
        ],
    }

    (RESULT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")

    print(json.dumps(summary, indent=2))
    print("DATABASE AND VLLM RECONCILIATION: PASS")
    print("HISTORICAL DATA PRESERVATION: PASS")
    print("ALL CONTAINERS UNCHANGED: PASS")
    print("EXP-028 RESILIENCE AND SCALING: PASS")


if __name__ == "__main__":
    asyncio.run(main())
