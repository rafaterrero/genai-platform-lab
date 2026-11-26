"""Validate application health and generation behavior."""

import argparse
import json
import time
import urllib.error
import urllib.request

PAYLOAD = {
    "product_id": "SKU-000123",
    "name": "Sterling Silver Bracelet",
    "category": "jewellery",
    "attributes": {
        "material": "sterling silver",
        "colour": "silver",
        "length_cm": 19,
        "style": "minimalist",
    },
    "language": "en-GB",
    "tone": "elegant",
    "max_words": 80,
}


def request(base_url, path, payload=None):
    data = None
    headers = {}

    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(
        base_url + path,
        data=data,
        headers=headers,
    )

    start = time.perf_counter()

    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            status = response.status
            body = json.load(response)
    except urllib.error.HTTPError as error:
        status = error.code
        body = json.load(error)

    elapsed = (time.perf_counter() - start) * 1000

    return status, body, elapsed


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--base-url",
        default="http://localhost:18001",
    )

    parser.add_argument(
        "--expect-unavailable",
        action="store_true",
    )

    args = parser.parse_args()
    base_url = args.base_url.rstrip("/")

    status, body, _ = request(base_url, "/health/live")

    assert status == 200
    assert body == {"status": "alive"}

    print("LIVENESS: PASS")

    status, body, _ = request(base_url, "/health/ready")

    if args.expect_unavailable:
        assert status == 503
        assert body == {"status": "not_ready"}
    else:
        assert status == 200
        assert body == {"status": "ready"}

    print(f"READINESS: PASS (HTTP {status})")

    status, body, elapsed = request(
        base_url,
        "/v1/descriptions/generate",
        PAYLOAD,
    )

    if args.expect_unavailable:
        assert status == 503
        assert body["error"]["code"] == ("INFERENCE_UNAVAILABLE")
    else:
        assert status == 200
        assert body["product_id"] == PAYLOAD["product_id"]
        assert body["description"]
        assert body["metadata"]["cache_status"] == "DISABLED"

        print(
            "Generation latency:",
            body["metadata"]["latency_ms"],
            "ms",
        )

    print(f"GENERATION: PASS (HTTP {status})")
    print(f"HTTP latency: {elapsed:.3f} ms")
    print("SMOKE TEST: PASS")


if __name__ == "__main__":
    main()
