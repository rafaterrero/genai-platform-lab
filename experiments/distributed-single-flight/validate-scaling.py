"""EXP-027: validate distributed coalescing across one to four replicas."""

import asyncio
import json
import runpy
import subprocess
import time
from collections import Counter
from pathlib import Path
from uuid import uuid4

import httpx

helpers = runpy.run_path("experiments/l2-cache/validate-l2.py")
snapshot = helpers["snapshot"]
metrics = helpers["metrics"]
make_payload = helpers["make_payload"]

RUN = uuid4().hex[:12]
RESULT = Path.home() / "genai-lab-results" / f"exp-027-{RUN}"
RESULT.mkdir(parents=True, exist_ok=False)

CONTAINERS = [
    "genai-lab-api-1",
    "genai-lab-postgres-1",
    "genai-lab-inference-1",
    "genai-lab-cache-redis-1",
    *[f"genai-l2-{name}-api-1" for name in "abcd"],
]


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


async def validate(client, replicas):
    start = asyncio.Event()
    count = replicas * 16

    async def request(index):
        port = 18002 + index % replicas
        payload = make_payload("repeated", 0)

        payload["product_id"] = f"dsf-{RUN}-{replicas}-{index}"
        payload["attributes"]["collection"] = f"dsf-{RUN}-{replicas}"

        await start.wait()

        response = await client.post(
            f"http://127.0.0.1:{port}/v2/descriptions/generate",
            json=payload,
        )

        response.raise_for_status()
        body = response.json()

        assert body["product_id"] == payload["product_id"]

        return body

    tasks = [asyncio.create_task(request(index)) for index in range(count)]

    await asyncio.sleep(0)

    started = time.perf_counter()
    start.set()

    responses = await asyncio.gather(*tasks)
    duration = time.perf_counter() - started

    statuses = Counter(body["metadata"]["cache_status"] for body in responses)

    generations = {body["generation_id"] for body in responses}
    deliveries = {body["delivery_id"] for body in responses}

    result = {
        "replicas": replicas,
        "requests": count,
        "generations": len(generations),
        "deliveries": len(deliveries),
        "statuses": dict(statuses),
        "duration_seconds": duration,
    }

    (RESULT / f"replicas-{replicas}.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )

    print(json.dumps(result, indent=2))

    assert len(generations) == 1
    assert len(deliveries) == count
    assert statuses["MISS"] == 1
    assert len({body["description"] for body in responses}) == 1

    for body in responses:
        metadata = body["metadata"]

        assert metadata["cache_status"] in {"MISS", "COALESCED", "L1_HIT", "L2_HIT"}

        if metadata["cache_status"] != "MISS":
            assert metadata["input_tokens"] == 0
            assert metadata["output_tokens"] == 0

    print(f"DISTRIBUTED COALESCING R={replicas}: PASS")

    return responses


async def main():
    initial = identity()
    before = snapshot()
    counters = metrics()

    responses = []

    async with httpx.AsyncClient(
        timeout=120,
        trust_env=False,
        limits=httpx.Limits(max_connections=64),
    ) as client:
        for replicas in (1, 2, 4):
            responses.extend(await validate(client, replicas))

    await asyncio.sleep(2)

    after = snapshot()
    final = metrics()

    generations = {b["generation_id"] for b in responses}
    deliveries = {b["delivery_id"] for b in responses}

    assert len(responses) == 112
    assert len(generations) == 3
    assert len(deliveries) == 112

    for table, expected in (
        ("generations", generations),
        ("deliveries", deliveries),
    ):
        assert set(after[table]) - set(before[table]) == expected
        assert all(after[table].get(k) == v for k, v in before[table].items())

    for body in responses:
        delivery = after["deliveries"][body["delivery_id"]]
        generation = after["generations"][body["generation_id"]]

        assert delivery["product_id"] == body["product_id"]
        assert delivery["generation_id"] == body["generation_id"]
        assert delivery["cache_status"] == body["metadata"]["cache_status"]
        assert generation["description"] == body["description"]
        assert (
            generation["generation_fingerprint"]
            == (body["metadata"]["generation_fingerprint"])
        )

    for metric, expected in (
        ("vllm:request_success_total", 3),
        (
            "vllm:prompt_tokens_total",
            sum(b["metadata"]["input_tokens"] for b in responses),
        ),
        (
            "vllm:generation_tokens_total",
            sum(b["metadata"]["output_tokens"] for b in responses),
        ),
    ):
        assert final[metric] - counters[metric] == expected, metric

    assert identity() == initial

    print("DATABASE AND VLLM RECONCILIATION: PASS")
    print("HISTORICAL DATA PRESERVATION: PASS")
    print("ALL CONTAINERS UNCHANGED: PASS")
    print("Total generations:", len(after["generations"]))
    print("Total deliveries:", len(after["deliveries"]))
    print(f"Results: {RESULT}")
    print("EXP-027 DISTRIBUTED SCALING: PASS")


if __name__ == "__main__":
    asyncio.run(main())
