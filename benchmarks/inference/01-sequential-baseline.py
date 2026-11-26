#!/usr/bin/env python3

import json
import os
import statistics
import time
import urllib.request

URL = os.getenv(
    "INFERENCE_URL",
    "http://localhost:18000/v1/chat/completions"
)

WARMUP = 3
ITERATIONS = 10

payload = {
    "model": "retail-description-model",
    "messages": [
        {
            "role": "system",
            "content": (
                "You are a retail product copywriter. "
                "Generate accurate product descriptions "
                "using only the provided attributes. "
                "Do not invent product characteristics."
            )
        },
        {
            "role": "user",
            "content": (
                "Write an elegant product description "
                "of no more than 80 words. "
                "Product: bracelet. "
                "Material: sterling silver. "
                "Colour: silver. Length: 19 cm. "
                "Style: minimalist. "
                "Language: British English."
            )
        }
    ],
    "temperature": 0,
    "max_tokens": 150,
    "seed": 42
}

if os.getenv("DISABLE_THINKING") == "1":
    payload["chat_template_kwargs"] = {
        "enable_thinking": False
    }


def generate():
    request = urllib.request.Request(
        URL,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    start = time.perf_counter()

    with urllib.request.urlopen(
        request, timeout=120
    ) as response:
        result = json.load(response)

    elapsed = time.perf_counter() - start

    return {
        "latency_ms": elapsed * 1000,
        "prompt_tokens": result["usage"]["prompt_tokens"],
        "output_tokens": result["usage"]["completion_tokens"],
        "output_tokens_per_second_e2e": (
            result["usage"]["completion_tokens"] / elapsed
        ),
        "finish_reason": result["choices"][0]["finish_reason"]
    }


print("=== SEQUENTIAL INFERENCE BASELINE ===")

print(f"\nWarm-up requests: {WARMUP}")

for _ in range(WARMUP):
    generate()

print(f"\nMeasured requests: {ITERATIONS}")

results = []

for i in range(ITERATIONS):
    result = generate()
    results.append(result)

    print(
        f"Request {i + 1:02d}: "
        f"{result['latency_ms']:.2f} ms | "
        f"{result['output_tokens']} tokens | "
        f"{result['output_tokens_per_second_e2e']:.2f} tok/s"
    )

latencies = [r["latency_ms"] for r in results]
throughputs = [
    r["output_tokens_per_second_e2e"] for r in results
]

print("\n=== RESULTS ===")
print(f"Requests: {len(results)}")
print(f"Mean latency: {statistics.mean(latencies):.2f} ms")
print(f"Median latency: {statistics.median(latencies):.2f} ms")
print(f"Min latency: {min(latencies):.2f} ms")
print(f"Max latency: {max(latencies):.2f} ms")
print(f"Mean output throughput: {statistics.mean(throughputs):.2f} tok/s")
print(f"Total output tokens: {sum(r['output_tokens'] for r in results)}")
print("BENCHMARK: COMPLETE")
