"""EXP-030: reconcile application, database and inference metrics."""

import runpy
import time
from uuid import uuid4

import httpx
from prometheus_client.parser import text_string_to_metric_families

h = runpy.run_path("experiments/l2-cache/validate-l2.py")


def scrape(client):
    response = client.get("/metrics")
    response.raise_for_status()

    return {
        (s.name, tuple(sorted(s.labels.items()))): s.value
        for family in text_string_to_metric_families(response.text)
        for s in family.samples
    }


def main():
    db_before = h["snapshot"]()
    gpu_before = h["metrics"]()

    prefix = uuid4().hex[:12]
    payload = h["make_payload"]("repeated", 0)
    payload["attributes"]["collection"] = prefix
    responses = []

    with httpx.Client(
        base_url="http://127.0.0.1:18002",
        timeout=120,
        trust_env=False,
    ) as client:
        before = scrape(client)

        for i, version, status in (
            (1, "v2", "MISS"),
            (2, "v2", "L1_HIT"),
            (3, "v1", "DISABLED"),
        ):
            product_id = f"metrics-{prefix}-{i}"

            r = client.post(
                f"/{version}/descriptions/generate",
                json={**payload, "product_id": product_id},
            )
            r.raise_for_status()
            body = r.json()

            assert body["product_id"] == product_id
            assert body["metadata"]["cache_status"] == status

            responses.append(body)
            print(f"{version.upper()} {status}: PASS")

        assert client.post("/v2/descriptions/generate", json={}).status_code == 422

        after = scrape(client)

    def delta(name, **labels):
        key = (name, tuple(sorted(labels.items())))
        return after.get(key, 0) - before.get(key, 0)

    for version, status, count in (
        ("v2", "200", 2),
        ("v2", "422", 1),
        ("v1", "200", 1),
    ):
        assert (
            delta(
                "genai_http_requests_total",
                version=version,
                status=status,
            )
            == count
        )

    for version, status in (
        ("v2", "MISS"),
        ("v2", "L1_HIT"),
        ("v1", "DISABLED"),
    ):
        assert (
            delta(
                "genai_generation_responses_total",
                version=version,
                cache_status=status,
            )
            == 1
        )

    assert (
        delta(
            "genai_inference_attempts_total",
            provider="vllm",
            outcome="completed",
        )
        == 2
    )

    for version, count in (("v1", 1), ("v2", 3)):
        assert (
            delta(
                "genai_http_request_duration_seconds_count",
                version=version,
            )
            == count
        )

        assert after[("genai_http_inflight", (("version", version),))] == 0

    print("HTTP AND CACHE METRICS: PASS")

    time.sleep(2)

    db_after = h["snapshot"]()
    gpu_after = h["metrics"]()

    generations = {b["generation_id"] for b in responses}
    deliveries = {b["delivery_id"] for b in responses[:2]}

    assert len(generations) == 2
    assert len(deliveries) == 2
    assert responses[0]["generation_id"] == responses[1]["generation_id"]

    for table, expected in (
        ("generations", generations),
        ("deliveries", deliveries),
    ):
        assert set(db_after[table]) - set(db_before[table]) == expected
        assert all(db_after[table].get(k) == v for k, v in db_before[table].items())

    for body in responses[:2]:
        row = db_after["deliveries"][body["delivery_id"]]
        assert row["generation_id"] == body["generation_id"]
        assert row["product_id"] == body["product_id"]
        assert row["cache_status"] == body["metadata"]["cache_status"]

    assert (
        gpu_after["vllm:request_success_total"]
        - gpu_before["vllm:request_success_total"]
    ) == 2

    for direction, metric, field in (
        ("input", "vllm:prompt_tokens_total", "input_tokens"),
        ("output", "vllm:generation_tokens_total", "output_tokens"),
    ):
        expected = sum(b["metadata"][field] for b in responses)

        assert (
            delta(
                "genai_inference_tokens_total",
                provider="vllm",
                direction=direction,
            )
            == expected
        )

        assert gpu_after[metric] - gpu_before[metric] == expected

    print("INFERENCE AND TOKEN METRICS: PASS")
    print("DATABASE AND VLLM RECONCILIATION: PASS")
    print("HISTORICAL DATA PRESERVATION: PASS")
    print("Total generations:", len(db_after["generations"]))
    print("Total deliveries:", len(db_after["deliveries"]))
    print("EXP-030 APPLICATION METRICS: PASS")


if __name__ == "__main__":
    main()
