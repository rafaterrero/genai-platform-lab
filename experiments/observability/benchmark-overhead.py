"""EXP-034: ABBA comparison of observability overhead."""

import asyncio
import json
import math
import runpy
import time
from pathlib import Path
from uuid import uuid4

import httpx

helpers = runpy.run_path("experiments/l2-cache/validate-l2.py")

CONCURRENCY = 16
WARMUP = 32
PORTS = {"A": 18002, "B": 18003}


def percentile(values, p):
    ordered = sorted(values)
    return ordered[math.ceil(len(ordered) * p) - 1]


async def run_round(mode, variant, samples):
    prefix = uuid4().hex[:12]
    base = helpers["make_payload"]("repeated", 0)

    async with httpx.AsyncClient(
        base_url=f"http://127.0.0.1:{PORTS[variant]}",
        timeout=120,
        trust_env=False,
    ) as client:

        async def request(index, expected):
            collection = f"{prefix}-{index}" if mode == "MISS" else prefix

            payload = {
                **base,
                "product_id": f"overhead-{prefix}-{index}",
                "attributes": {
                    **base["attributes"],
                    "collection": collection,
                },
            }

            started = time.perf_counter()

            response = await client.post("/v2/descriptions/generate", json=payload)

            elapsed = (time.perf_counter() - started) * 1000

            response.raise_for_status()
            actual = response.json()["metadata"]["cache_status"]

            assert actual == expected, (expected, actual)

            return elapsed

        async def batch(start, count):
            indices = iter(range(start, start + count))
            latencies = []

            async def worker():
                for index in indices:
                    latencies.append(await request(index, mode))

            started = time.perf_counter()

            await asyncio.gather(*(worker() for _ in range(CONCURRENCY)))

            return latencies, time.perf_counter() - started

        if mode == "L1_HIT":
            await request(-1, "MISS")

        await batch(0, WARMUP)

        latencies, elapsed = await batch(WARMUP, samples)

    assert len(latencies) == samples

    row = {
        "mode": mode,
        "variant": variant,
        "samples": samples,
        "elapsed_seconds": elapsed,
        "throughput_rps": samples / elapsed,
        "p50_ms": percentile(latencies, 0.50),
        "p95_ms": percentile(latencies, 0.95),
        "p99_ms": percentile(latencies, 0.99),
        "latencies_ms": latencies,
    }

    print(
        f"{mode:6} {variant} | "
        f"{row['throughput_rps']:8.3f} req/s | "
        f"P95 {row['p95_ms']:8.3f} ms",
        flush=True,
    )

    return row


async def benchmark():
    rows = []

    for mode, samples in (("MISS", 128), ("L1_HIT", 512)):
        for variant in "ABBA":
            rows.append(await run_round(mode, variant, samples))
            await asyncio.sleep(2)

    return rows


def aggregate(rows, mode, variant):
    selected = [r for r in rows if r["mode"] == mode and r["variant"] == variant]

    latencies = [value for row in selected for value in row["latencies_ms"]]

    return {
        "throughput_rps": len(latencies) / sum(r["elapsed_seconds"] for r in selected),
        "p50_ms": percentile(latencies, 0.50),
        "p95_ms": percentile(latencies, 0.95),
        "p99_ms": percentile(latencies, 0.99),
    }


def main():
    import sys

    rows = asyncio.run(benchmark())
    summary = {}

    for mode in ("MISS", "L1_HIT"):
        a = aggregate(rows, mode, "A")
        b = aggregate(rows, mode, "B")

        throughput_loss = 100 * (1 - a["throughput_rps"] / b["throughput_rps"])

        p95_increase = 100 * (a["p95_ms"] / b["p95_ms"] - 1)

        passed = throughput_loss <= 5 and p95_increase <= 10

        summary[mode] = {
            "instrumented": a,
            "baseline": b,
            "throughput_loss_pct": throughput_loss,
            "p95_increase_pct": p95_increase,
            "passed": passed,
        }

        print(f"\n=== {mode} ===")
        print(f"Throughput loss: {throughput_loss:.3f}%")
        print(f"P95 increase: {p95_increase:.3f}%")
        print("PERFORMANCE GATE:", "PASS" if passed else "FAIL")

    Path(sys.argv[1]).write_text(
        json.dumps({"rounds": rows, "summary": summary}, indent=2) + "\n"
    )

    print("\nEXP-034 MEASUREMENT: COMPLETE")
    print(
        "EXP-034 PERFORMANCE GATE:",
        "PASS" if all(s["passed"] for s in summary.values()) else "FAIL",
    )


if __name__ == "__main__":
    main()
