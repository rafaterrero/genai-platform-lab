"""Validate real L1 caching and durable independent deliveries."""

import asyncio
import json
import os
import runpy
import subprocess
from collections import Counter
from uuid import UUID, uuid4

import httpx

baseline = runpy.run_path("benchmarks/application/01-async-baseline.py")

metrics_snapshot = baseline["metrics_snapshot"]
make_payload = baseline["make_payload"]


def database_snapshot():
    sql = """
    SELECT json_build_object(
        'generations', (
            SELECT coalesce(
                json_object_agg(generation_id::text, to_jsonb(g)),
                '{}'::json
            ) FROM genai.generations AS g
        ),
        'deliveries', (
            SELECT coalesce(
                json_object_agg(delivery_id::text, to_jsonb(d)),
                '{}'::json
            ) FROM genai.generation_deliveries AS d
        )
    );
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
                -h 127.0.0.1 -U lab_admin -d genai_platform
            """,
        ],
        input=sql,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )

    return json.loads(result.stdout)


async def main():
    before = database_snapshot()
    metrics_before = metrics_snapshot()
    prefix = f"l1-{uuid4().hex}"
    payload = make_payload("repeated", 0)

    async with httpx.AsyncClient(
        base_url=os.environ.get("GENAI_VALIDATION_BASE_URL", "http://127.0.0.1:18002"),
        timeout=120,
        trust_env=False,
    ) as client:

        async def generate(index, length=19.0, version=2):
            request = {
                **payload,
                "product_id": f"{prefix}-{index}",
                "attributes": {
                    **payload["attributes"],
                    "length_cm": length,
                    "collection": prefix,
                },
            }

            response = await client.post(
                f"/v{version}/descriptions/generate",
                json=request,
            )

            response.raise_for_status()
            body = response.json()

            UUID(body["generation_id"])
            assert body["product_id"] == request["product_id"]
            assert body["description"]

            return body

        first = await generate(0)
        second = await generate(1)

        assert first["metadata"]["cache_status"] == "MISS"
        assert second["metadata"]["cache_status"] == "L1_HIT"
        assert first["generation_id"] == second["generation_id"]
        assert first["description"] == second["description"]
        assert first["delivery_id"] != second["delivery_id"]

        print("REAL COLD MISS: PASS")
        print("REAL L1 HIT: PASS")

        burst = await asyncio.gather(
            *(generate(index, length=20.0) for index in range(2, 18))
        )

        statuses = Counter(body["metadata"]["cache_status"] for body in burst)

        assert statuses["MISS"] == 1
        assert statuses["COALESCED"] > 0
        assert statuses["COALESCED"] + statuses["L1_HIT"] == 15
        assert len({b["generation_id"] for b in burst}) == 1

        print("Concurrent outcomes:", dict(statuses))
        print("REAL SINGLE-FLIGHT: PASS")

        legacy = await generate(18, version=1)

        assert legacy["metadata"]["cache_status"] == "DISABLED"
        assert "delivery_id" not in legacy

        print("V1 COMPATIBILITY: PASS")

    await asyncio.sleep(2)

    metrics_after = metrics_snapshot()
    after = database_snapshot()

    v2 = [first, second, *burst]
    responses = [*v2, legacy]

    generation_ids = {b["generation_id"] for b in responses}
    delivery_ids = {b["delivery_id"] for b in v2}

    assert len(generation_ids) == 3
    assert len(delivery_ids) == 18

    for table, expected in (
        ("generations", generation_ids),
        ("deliveries", delivery_ids),
    ):
        original = before[table]
        current = after[table]

        assert set(current) - set(original) == expected

        assert all(current.get(key) == value for key, value in original.items())

    for body in v2:
        delivery = after["deliveries"][body["delivery_id"]]
        generation = after["generations"][body["generation_id"]]
        metadata = body["metadata"]

        assert delivery["product_id"] == body["product_id"]
        assert delivery["generation_id"] == body["generation_id"]
        assert delivery["cache_status"] == metadata["cache_status"]

        assert generation["description"] == body["description"]
        assert (
            generation["generation_fingerprint"] == (metadata["generation_fingerprint"])
        )
        assert generation["model_id"] == metadata["model"]
        assert generation["input_tokens"] == metadata["original_input_tokens"]
        assert generation["output_tokens"] == metadata["original_output_tokens"]

        assert (
            delivery["pre_persistence_latency_ms"]
            == (metadata["pre_persistence_latency_ms"])
        )

        if metadata["cache_status"] != "MISS":
            assert metadata["input_tokens"] == 0
            assert metadata["output_tokens"] == 0

    assert (
        after["generations"][legacy["generation_id"]]["generation_fingerprint"]
        == first["metadata"]["generation_fingerprint"]
    )

    expected_metrics = {
        "vllm:request_success_total": 3,
        "vllm:prompt_tokens_total": sum(
            b["metadata"]["input_tokens"] for b in responses
        ),
        "vllm:generation_tokens_total": sum(
            b["metadata"]["output_tokens"] for b in responses
        ),
    }

    for metric, expected in expected_metrics.items():
        assert metrics_after[metric] - metrics_before[metric] == expected, metric

    print("VLLM REQUEST AND TOKEN RECONCILIATION: PASS")
    print("EFFECTIVE FINGERPRINT COMPATIBILITY: PASS")
    print("EXACT GENERATION UUID RECONCILIATION: PASS")
    print("EXACT DELIVERY UUID RECONCILIATION: PASS")
    print("HISTORICAL DATA PRESERVATION: PASS")

    print(
        json.dumps(
            {
                "http_requests": 19,
                "inference_operations": 3,
                "new_generations": 3,
                "new_deliveries": 18,
                "concurrent_outcomes": dict(statuses),
                "total_generations": len(after["generations"]),
                "total_deliveries": len(after["deliveries"]),
            },
            indent=2,
        )
    )

    print("EXP-023 REAL L1 VALIDATION: PASS")


if __name__ == "__main__":
    asyncio.run(main())
