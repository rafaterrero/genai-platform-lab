"""Verify that cached deliveries still require durable persistence."""

import runpy
import subprocess
import time
from uuid import uuid4

import httpx

validation = runpy.run_path("experiments/l1-cache/validate-l1.py")

database_snapshot = validation["database_snapshot"]
metrics_snapshot = validation["metrics_snapshot"]
make_payload = validation["make_payload"]

CANDIDATE = "genai-l1-candidate-api-1"
NETWORK = "genai-lab_database"

CONTAINERS = [
    CANDIDATE,
    "genai-lab-api-1",
    "genai-lab-postgres-1",
    "genai-lab-inference-1",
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
    initial_identity = identity()

    prefix = f"failure-{uuid4().hex}"

    payload = make_payload("repeated", 0)
    payload["attributes"]["collection"] = prefix

    before = database_snapshot()

    with httpx.Client(
        base_url="http://127.0.0.1:18002",
        timeout=45,
        trust_env=False,
    ) as client:

        def generate(suffix):
            return client.post(
                "/v2/descriptions/generate",
                json={
                    **payload,
                    "product_id": f"{prefix}-{suffix}",
                },
            )

        warm = generate("warm")
        warm.raise_for_status()
        original = warm.json()

        assert original["metadata"]["cache_status"] == "MISS"

        warmed = database_snapshot()

        assert set(warmed["generations"]) - set(before["generations"]) == {
            original["generation_id"]
        }

        assert set(warmed["deliveries"]) - set(before["deliveries"]) == {
            original["delivery_id"]
        }

        time.sleep(2)
        metrics_before = metrics_snapshot()

        print("CACHE WARMED: PASS")

        docker("network", "disconnect", NETWORK, CANDIDATE)

        try:
            failed = generate("failed")

            assert failed.status_code in {500, 503}

            code = failed.json()["error"]["code"]

            assert code in {
                "PERSISTENCE_UNAVAILABLE",
                "PERSISTENCE_TIMEOUT",
                "PERSISTENCE_COMMIT_UNKNOWN",
                "PERSISTENCE_ERROR",
            }

            print(f"FAILED DELIVERY HTTP: {failed.status_code}")
            print(f"ERROR CODE: {code}")

            assert database_snapshot() == warmed

            print("NO ADDITIONAL DATABASE WRITES: PASS")
            print("CACHED SUCCESS WITH FAILED PERSISTENCE: REJECTED")

        finally:
            docker("network", "connect", NETWORK, CANDIDATE)
            print("DATABASE NETWORK RESTORED: PASS")

        for _ in range(30):
            try:
                ready = client.get("/health/ready", timeout=5)

                if ready.status_code == 200:
                    break
            except httpx.RequestError:
                pass

            time.sleep(1)
        else:
            raise RuntimeError("Candidate readiness did not recover")

        recovered = generate("recovered")
        recovered.raise_for_status()
        body = recovered.json()

        assert body["metadata"]["cache_status"] == "L1_HIT"
        assert body["generation_id"] == original["generation_id"]
        assert body["delivery_id"] != original["delivery_id"]
        assert body["metadata"]["input_tokens"] == 0
        assert body["metadata"]["output_tokens"] == 0

        print("DATABASE RECOVERY: PASS")
        print("ORIGINAL CACHE ENTRY PRESERVED: PASS")

    after = database_snapshot()

    assert after["generations"] == warmed["generations"]

    assert set(after["deliveries"]) - set(warmed["deliveries"]) == {body["delivery_id"]}

    assert all(
        after["deliveries"][key] == value for key, value in warmed["deliveries"].items()
    )

    time.sleep(2)

    metrics_after = metrics_snapshot()

    for metric in (
        "vllm:request_success_total",
        "vllm:prompt_tokens_total",
        "vllm:generation_tokens_total",
    ):
        assert metrics_after[metric] == metrics_before[metric]

    assert identity() == initial_identity

    print("NO ADDITIONAL INFERENCE: PASS")
    print("ALL CONTAINERS UNCHANGED: PASS")
    print("Total generations:", len(after["generations"]))
    print("Total deliveries:", len(after["deliveries"]))
    print("CACHE PERSISTENCE FAILURE VALIDATION: PASS")


if __name__ == "__main__":
    main()
