"""Measure application performance under concurrent closed-loop load."""

import argparse
import asyncio
import csv
import json
import math
import statistics
import subprocess
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx

BASE_URL = "http://127.0.0.1:18001"

COUNTERS = (
    "vllm:prompt_tokens_total",
    "vllm:generation_tokens_total",
    "vllm:prompt_tokens_cached_total",
    "vllm:prefix_cache_queries_total",
    "vllm:prefix_cache_hits_total",
    "vllm:request_success_total",
    "vllm:num_preemptions_total",
    "vllm:admission_rejections_total",
)

HISTOGRAMS = (
    "vllm:time_to_first_token_seconds",
    "vllm:inter_token_latency_seconds",
    "vllm:request_queue_time_seconds",
    "vllm:request_prefill_time_seconds",
    "vllm:request_decode_time_seconds",
    "vllm:e2e_request_latency_seconds",
)


def make_payload(workload, index):
    length = 19.0
    product_id = "SKU-000123"

    if workload == "unique":
        product_id = f"SKU-{index:08d}"
        length = round(15 + index / 1000, 3)

    return {
        "product_id": product_id,
        "name": "Sterling Silver Bracelet",
        "category": "jewellery",
        "attributes": {
            "material": "sterling silver",
            "colour": "silver",
            "length_cm": length,
            "style": "minimalist",
        },
        "language": "en-GB",
        "tone": "elegant",
        "max_words": 80,
    }


def metrics_snapshot():
    command = [
        "docker",
        "compose",
        "exec",
        "-T",
        "api",
        "python",
        "-c",
        "import urllib.request; "
        "print(urllib.request.urlopen("
        "'http://inference:8000/metrics', "
        "timeout=10).read().decode())",
    ]

    content = subprocess.check_output(command, text=True, timeout=30)

    names = set(COUNTERS)

    for histogram in HISTOGRAMS:
        names.add(histogram + "_sum")
        names.add(histogram + "_count")

    values = {}

    for line in content.splitlines():
        if not line or line.startswith("#"):
            continue

        fields = line.rsplit(None, 1)

        if len(fields) != 2:
            continue

        name = fields[0].split("{", 1)[0]

        if name in names:
            values[name] = values.get(name, 0.0) + float(fields[1])

    return values


def percentile(values, p):
    if not values:
        return None

    ordered = sorted(values)

    index = max(0, math.ceil(len(ordered) * p / 100) - 1)

    return ordered[index]


async def generate(client, payload, index):
    start = time.perf_counter()

    result = {
        "request_index": index,
        "status": 0,
        "success": False,
        "http_ms": None,
        "generation_ms": None,
        "input_tokens": None,
        "output_tokens": None,
        "cache_status": "",
        "error": "",
    }

    try:
        response = await client.post(
            "/v1/descriptions/generate",
            json=payload,
        )

        result["status"] = response.status_code

        if response.status_code == 200:
            body = response.json()
            metadata = body["metadata"]

            result.update(
                {
                    "generation_ms": metadata["latency_ms"],
                    "input_tokens": metadata["input_tokens"],
                    "output_tokens": metadata["output_tokens"],
                    "cache_status": metadata["cache_status"],
                }
            )

            result["success"] = (
                body["product_id"] == payload["product_id"]
                and bool(body["description"])
                and metadata["cache_status"] == "DISABLED"
            )

            if not result["success"]:
                result["error"] = "INVALID_RESPONSE"

        else:
            result["error"] = f"HTTP_{response.status_code}"

    except httpx.HTTPError as error:
        result["error"] = type(error).__name__

    except (ValueError, KeyError, TypeError):
        result["error"] = "INVALID_RESPONSE"

    finally:
        result["http_ms"] = (time.perf_counter() - start) * 1000

    return result


async def run_requests(client, workload, count, concurrency, offset):
    queue = asyncio.Queue()

    for index in range(count):
        queue.put_nowait(offset + index)

    results = []

    async def worker():
        while True:
            try:
                index = queue.get_nowait()
            except asyncio.QueueEmpty:
                return

            result = await generate(
                client,
                make_payload(workload, index),
                index,
            )

            results.append(result)

    start = time.perf_counter()

    await asyncio.gather(*(worker() for _ in range(concurrency)))

    duration = time.perf_counter() - start

    return results, duration


def latency_summary(values):
    return {
        "min": min(values, default=None),
        "mean": statistics.mean(values) if values else None,
        "p50": percentile(values, 50),
        "p90": percentile(values, 90),
        "p95": percentile(values, 95),
        "p99": percentile(values, 99),
        "max": max(values, default=None),
    }


def metric_deltas(before, after):
    deltas = {}

    for name in sorted(before.keys() | after.keys()):
        if name not in before or name not in after:
            deltas[name] = None

        elif after[name] < before[name]:
            raise RuntimeError(f"Metric counter reset: {name}")

        else:
            deltas[name] = after[name] - before[name]

    return deltas


def summarize(rows, duration, before, after):
    successful = [row for row in rows if row["success"]]

    input_tokens = sum(row["input_tokens"] or 0 for row in successful)

    output_tokens = sum(row["output_tokens"] or 0 for row in successful)

    deltas = metric_deltas(before, after)

    queries = deltas.get("vllm:prefix_cache_queries_total")

    hits = deltas.get("vllm:prefix_cache_hits_total")

    histogram_means = {}

    for name in HISTOGRAMS:
        total = deltas.get(name + "_sum")
        count = deltas.get(name + "_count")

        histogram_means[name] = (
            total / count * 1000 if count and total is not None else None
        )

    return {
        "requests": len(rows),
        "successful": len(successful),
        "failed": len(rows) - len(successful),
        "error_rate": 1 - len(successful) / len(rows),
        "duration_s": duration,
        "requests_per_second": len(successful) / duration,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "input_tokens_per_second": input_tokens / duration,
        "output_tokens_per_second": output_tokens / duration,
        "http_latency_ms": latency_summary([row["http_ms"] for row in successful]),
        "generation_latency_ms": latency_summary(
            [row["generation_ms"] for row in successful]
        ),
        "http_statuses": dict(Counter(row["status"] for row in rows)),
        "errors": dict(Counter(row["error"] for row in rows if row["error"])),
        "cache_statuses": dict(Counter(row["cache_status"] for row in successful)),
        "prefix_cache_hit_ratio": (
            hits / queries if queries and hits is not None else None
        ),
        "vllm_counter_deltas": deltas,
        "vllm_histogram_means_ms": histogram_means,
    }


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, lineterminator="\n", fieldnames=list(rows[0]))

        writer.writeheader()
        writer.writerows(rows)


async def benchmark(args):
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")

    directory = args.output / run_id
    directory.mkdir(parents=True, exist_ok=False)

    summaries = []

    for workload in ("repeated", "unique"):
        for concurrency in args.concurrency:
            label = f"{workload}-c{concurrency}"

            print(f"\n=== {label.upper()} ===")

            limits = httpx.Limits(
                max_connections=concurrency,
                max_keepalive_connections=concurrency,
            )

            async with httpx.AsyncClient(
                base_url=BASE_URL,
                limits=limits,
                timeout=90,
                trust_env=False,
            ) as client:
                warmup, _ = await run_requests(
                    client,
                    workload,
                    args.warmup,
                    concurrency,
                    0,
                )

                if not all(row["success"] for row in warmup):
                    raise RuntimeError("Warmup failed")

                await asyncio.sleep(2)
                before = metrics_snapshot()
                started_at = datetime.now(UTC).isoformat()

                rows, duration = await run_requests(
                    client,
                    workload,
                    args.requests,
                    concurrency,
                    args.warmup,
                )

                # Allow metrics publication to settle.
                finished_at = datetime.now(UTC).isoformat()

                await asyncio.sleep(2)

                after = metrics_snapshot()

            write_csv(directory / f"{label}.csv", rows)

            summary = summarize(rows, duration, before, after)

            summary.update(
                {
                    "workload": workload,
                    "concurrency": concurrency,
                    "warmup_requests": args.warmup,
                    "started_at_utc": started_at,
                    "finished_at_utc": finished_at,
                    "metrics_before": before,
                    "metrics_after": after,
                }
            )

            summaries.append(summary)

            (directory / "summary.json").write_text(
                json.dumps(
                    summaries,
                    indent=2,
                    allow_nan=False,
                ),
                encoding="utf-8",
            )

            print(
                "Successful:",
                summary["successful"],
                "/",
                summary["requests"],
            )

            print(
                "Throughput:",
                round(summary["requests_per_second"], 3),
                "req/s",
            )

            print(
                "HTTP P50:",
                summary["http_latency_ms"]["p50"],
                "ms",
            )

            print(
                "HTTP P95:",
                summary["http_latency_ms"]["p95"],
                "ms",
            )

            print(
                "Prefix cache hit ratio:",
                summary["prefix_cache_hit_ratio"],
            )

            print("Errors:", summary["errors"])

    print("\nBENCHMARK COMPLETE")
    print("Result directory:", directory.name)

    if any(row["failed"] for row in summaries):
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--concurrency",
        type=int,
        nargs="+",
        default=[1, 2, 4, 8, 16],
    )

    parser.add_argument("--requests", type=int, default=100)

    parser.add_argument("--warmup", type=int, default=10)

    parser.add_argument(
        "--output",
        type=Path,
        required=True,
    )

    args = parser.parse_args()

    if (
        args.requests < 1
        or args.warmup < 1
        or any(c < 1 for c in args.concurrency)
        or len(set(args.concurrency)) != len(args.concurrency)
    ):
        parser.error("Invalid benchmark parameters")

    asyncio.run(benchmark(args))


if __name__ == "__main__":
    main()
