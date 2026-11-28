"""EXP-025: distributed cache reuse and dependency recovery."""

import json
import runpy
import subprocess
import time
from uuid import uuid4

import httpx

helpers = runpy.run_path("experiments/l1-cache/validate-l1.py")
snapshot = helpers["database_snapshot"]
metrics = helpers["metrics_snapshot"]
make_payload = helpers["make_payload"]

NETWORK = "genai-lab_cache"
REPLICA = "genai-l2-b-api-1"

CONTAINERS = [
    "genai-lab-api-1",
    "genai-lab-postgres-1",
    "genai-lab-inference-1",
    "genai-lab-cache-redis-1",
    "genai-l2-a-api-1",
    REPLICA,
]


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=30)


def identity():
    return docker(
        "inspect",
        "--format",
        "{{.Id}} {{.State.StartedAt}}",
        *CONTAINERS,
    )


def main():
    initial = identity()
    before = snapshot()
    counters = metrics()
    prefix = uuid4().hex[:16]
    responses = []

    with httpx.Client(timeout=120, trust_env=False) as client:

        def request(port, index, scenario, expected):
            payload = make_payload("repeated", 0)
            payload["product_id"] = f"l2-{prefix}-{index}"
            payload["attributes"]["collection"] = f"{prefix}-{scenario}"

            response = client.post(
                f"http://127.0.0.1:{port}/v2/descriptions/generate",
                json=payload,
            )
            response.raise_for_status()
            body = response.json()
            meta = body["metadata"]

            assert body["product_id"] == payload["product_id"]
            assert meta["cache_status"] == expected, meta["cache_status"]

            if expected != "MISS":
                assert meta["input_tokens"] == meta["output_tokens"] == 0

            responses.append(body)
            print(f"Port {port} / {expected}: PASS")
            return body

        a = request(18002, 1, "shared", "MISS")
        request(18002, 2, "shared", "L1_HIT")
        request(18003, 3, "shared", "L2_HIT")
        request(18003, 4, "shared", "L1_HIT")

        assert len({b["generation_id"] for b in responses}) == 1
        assert all(b["description"] == a["description"] for b in responses)

        print("CROSS-REPLICA REUSE: PASS")

        docker("network", "disconnect", NETWORK, REPLICA)

        try:
            networks = json.loads(
                docker(
                    "inspect",
                    REPLICA,
                    "--format",
                    "{{json .NetworkSettings.Networks}}",
                )
            )
            assert NETWORK not in networks

            ready = client.get("http://127.0.0.1:18003/health/ready")
            assert ready.status_code == 200

            b = request(18003, 5, "shared", "L1_HIT")
            assert b["generation_id"] == a["generation_id"]

            request(18003, 6, "offline", "MISS")
            print("REDIS FAILURE DEGRADATION: PASS")

        finally:
            docker("network", "connect", NETWORK, REPLICA)

        a = request(18002, 7, "recovery", "MISS")
        b = request(18003, 8, "recovery", "L2_HIT")

        assert a["generation_id"] == b["generation_id"]
        print("REDIS RECOVERY: PASS")

    time.sleep(2)

    after = snapshot()
    final_counters = metrics()

    generations = {b["generation_id"] for b in responses}
    deliveries = {b["delivery_id"] for b in responses}

    assert len(generations) == 3
    assert len(deliveries) == 8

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
        assert generation["generation_fingerprint"] == meta["generation_fingerprint"]
        assert generation["input_tokens"] == meta["original_input_tokens"]
        assert generation["output_tokens"] == meta["original_output_tokens"]

    expected = {
        "vllm:request_success_total": 3,
        "vllm:prompt_tokens_total": sum(
            b["metadata"]["input_tokens"] for b in responses
        ),
        "vllm:generation_tokens_total": sum(
            b["metadata"]["output_tokens"] for b in responses
        ),
    }

    for key, value in expected.items():
        assert final_counters[key] - counters[key] == value, key

    assert identity() == initial

    print("VLLM RECONCILIATION: PASS")
    print("DATABASE RECONCILIATION: PASS")
    print("HISTORICAL DATA PRESERVATION: PASS")
    print("ALL CONTAINERS UNCHANGED: PASS")
    print("Total generations:", len(after["generations"]))
    print("Total deliveries:", len(after["deliveries"]))
    print("EXP-025 DISTRIBUTED L2 VALIDATION: PASS")


if __name__ == "__main__":
    main()
