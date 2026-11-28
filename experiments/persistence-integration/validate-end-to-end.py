"""Validate HTTP generation and independent database visibility."""

import json
import os
import re
import subprocess
import time
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

BASE_URL = os.getenv(
    "GENAI_VALIDATION_BASE_URL",
    "http://127.0.0.1:18002",
)

payload = {
    "product_id": f"e2e-{uuid4().hex}",
    "name": "Sterling Silver Bracelet",
    "category": "jewellery",
    "attributes": {
        "material": "sterling silver",
        "length_cm": 19,
    },
    "language": "en-GB",
    "tone": "elegant",
    "max_words": 80,
}


def generate():
    request = Request(
        f"{BASE_URL}/v1/descriptions/generate",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    started = time.perf_counter()

    with urlopen(request, timeout=105) as response:
        assert response.status == 200
        body = json.load(response)

    elapsed = (time.perf_counter() - started) * 1000

    print(f"HTTP generation latency: {elapsed:.3f} ms")

    return body


def database_record(generation_id):
    identifier = UUID(generation_id)

    sql = f"""
        SELECT row_to_json(g)
        FROM genai.generations AS g
        WHERE generation_id = '{identifier}'::uuid;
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

            exec psql -X -w -At \
                -v ON_ERROR_STOP=1 \
                -h 127.0.0.1 \
                -U lab_admin \
                -d genai_platform
            """,
        ],
        input=sql,
        capture_output=True,
        text=True,
        check=True,
    )

    return json.loads(result.stdout)


def validate(response, record):
    metadata = response["metadata"]

    assert response["generation_id"] == record["generation_id"]
    assert response["product_id"] == record["product_id"]
    assert response["description"] == record["description"]

    assert metadata["model"] == record["model_id"]
    assert metadata["prompt_version"] == record["prompt_version"]
    assert metadata["input_tokens"] == record["input_tokens"]
    assert metadata["output_tokens"] == record["output_tokens"]
    assert metadata["cache_status"] == "DISABLED"

    assert record["provider_name"] == "vllm"
    assert record["model_profile"] == "retail-fast"
    assert record["model_id"] == "Qwen/Qwen3.5-4B"
    assert record["serving_id"] == "retail-description-model"
    assert record["reported_model"] == "retail-description-model"

    assert record["configured_revision"] == ("851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a")

    assert record["verified_revision"] is None
    assert record["revision_evidence"] is None

    assert record["deployment_version"] == ("exp-019-qwen35-pinned-v1")

    assert re.fullmatch(
        r"[a-f0-9]{64}",
        record["generation_fingerprint"],
    )

    assert len(record) == 26

    print("HTTP RESPONSE / DATABASE CONSISTENCY: PASS")
    print("MODEL PROVENANCE MAPPING: PASS")
    print("RELATIONAL RECORD: PASS (26/26)")
    print("Generation UUID:", record["generation_id"])
    print("Generation fingerprint:", record["generation_fingerprint"])
    print("Inference latency:", record["inference_latency_ms"])
    print("Pre-persistence latency:", record["generation_latency_ms"])


first_response = generate()
first_record = database_record(first_response["generation_id"])
validate(first_response, first_record)

second_response = generate()
second_record = database_record(second_response["generation_id"])
validate(second_response, second_record)

assert first_record["generation_id"] != second_record["generation_id"]

print("INDEPENDENT GENERATION UUIDS: PASS")

assert first_record["generation_fingerprint"] == second_record["generation_fingerprint"]

print("REPEATED GENERATION FINGERPRINT: PASS")

print("END-TO-END PERSISTENCE VALIDATION: PASS")
