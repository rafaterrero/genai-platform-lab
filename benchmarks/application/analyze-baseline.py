"""Analyze application benchmarks and correlated GPU telemetry."""

import argparse
import csv
import json
import statistics
from datetime import UTC, datetime
from pathlib import Path


def load_gpu_samples(path):
    samples = []

    with path.open(encoding="utf-8") as stream:
        for record in csv.DictReader(stream):
            row = {
                key.strip().split(" [", 1)[0]: value.strip()
                for key, value in record.items()
                if key is not None and value is not None
            }

            samples.append(
                {
                    "timestamp": datetime.strptime(
                        row["timestamp"],
                        "%Y/%m/%d %H:%M:%S.%f",
                    ).replace(tzinfo=UTC),
                    "gpu_index": int(row["index"]),
                    "gpu_util": float(row["utilization.gpu"]),
                    "memory_util": float(row["utilization.memory"]),
                    "memory_used": float(row["memory.used"]),
                    "temperature": float(row["temperature.gpu"]),
                    "power": float(row["power.draw"]),
                }
            )

    if not samples:
        raise RuntimeError("No GPU samples available")

    if len({s["gpu_index"] for s in samples}) != 1:
        raise RuntimeError("Expected a single GPU")

    return samples


def analyze(row, samples):
    start = datetime.fromisoformat(row["started_at_utc"])
    end = datetime.fromisoformat(row["finished_at_utc"])

    window = [sample for sample in samples if start <= sample["timestamp"] <= end]

    counters = row["vllm_counter_deltas"]
    timings = row["vllm_histogram_means_ms"]

    reconciliation = all(
        (
            row["successful"] == counters.get("vllm:request_success_total"),
            row["input_tokens"] == counters.get("vllm:prompt_tokens_total"),
            row["output_tokens"] == counters.get("vllm:generation_tokens_total"),
        )
    )

    result = {
        "workload": row["workload"],
        "concurrency": row["concurrency"],
        "requests": row["requests"],
        "successful": row["successful"],
        "failed": row["failed"],
        "duration_s": row["duration_s"],
        "requests_per_second": row["requests_per_second"],
        "input_tokens": row["input_tokens"],
        "output_tokens": row["output_tokens"],
        "output_tokens_per_second": row["output_tokens_per_second"],
        "http_mean_ms": row["http_latency_ms"]["mean"],
        "http_p50_ms": row["http_latency_ms"]["p50"],
        "http_p95_ms": row["http_latency_ms"]["p95"],
        "http_p99_ms": row["http_latency_ms"]["p99"],
        "prefix_queries": counters.get("vllm:prefix_cache_queries_total"),
        "prefix_hits": counters.get("vllm:prefix_cache_hits_total"),
        "cached_prompt_tokens": counters.get("vllm:prompt_tokens_cached_total"),
        "preemptions": counters.get("vllm:num_preemptions_total"),
        "admission_rejections": counters.get("vllm:admission_rejections_total"),
        "ttft_mean_ms": timings.get("vllm:time_to_first_token_seconds"),
        "inter_token_mean_ms": timings.get("vllm:inter_token_latency_seconds"),
        "queue_mean_ms": timings.get("vllm:request_queue_time_seconds"),
        "prefill_mean_ms": timings.get("vllm:request_prefill_time_seconds"),
        "decode_mean_ms": timings.get("vllm:request_decode_time_seconds"),
        "engine_e2e_mean_ms": timings.get("vllm:e2e_request_latency_seconds"),
        "reconciliation": reconciliation,
        "gpu_samples": len(window),
    }

    for key in (
        "gpu_util",
        "memory_util",
        "memory_used",
        "temperature",
        "power",
    ):
        values = [sample[key] for sample in window]

        result[f"{key}_mean"] = statistics.mean(values) if values else None

        result[f"{key}_max"] = max(values, default=None)

    power = result["power_mean"]

    energy = power * row["duration_s"] if power is not None else None

    result["estimated_gpu_energy_j"] = energy

    result["estimated_gpu_j_per_request"] = (
        energy / row["successful"] if energy is not None and row["successful"] else None
    )

    result["estimated_gpu_j_per_output_token"] = (
        energy / row["output_tokens"]
        if energy is not None and row["output_tokens"]
        else None
    )

    return result


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("result_directory", type=Path)

    args = parser.parse_args()
    root = args.result_directory

    summaries = list(root.glob("*/summary.json"))

    if len(summaries) != 1:
        raise RuntimeError("Expected exactly one summary.json")

    rows = json.loads(summaries[0].read_text(encoding="utf-8"))

    samples = load_gpu_samples(root / "gpu-telemetry.csv")

    results = [analyze(row, samples) for row in rows]

    output = root / "consolidated-analysis.csv"

    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream, lineterminator="\n", fieldnames=list(results[0])
        )
        writer.writeheader()
        writer.writerows(results)

    print("GPU records:", len(samples))
    print("Scenarios:", len(results))

    for result in results:
        print(f"\n=== {result['workload'].upper()}-C{result['concurrency']} ===")

        for key, value in result.items():
            if key in ("workload", "concurrency"):
                continue

            if isinstance(value, float):
                value = round(value, 3)

            print(f"{key}: {value}")

    print("\n=== VALIDATION ===")

    valid = all(
        result["reconciliation"] and result["gpu_samples"] > 0 and result["failed"] == 0
        for result in results
    )

    print(
        "Measured requests:",
        sum(r["requests"] for r in results),
    )

    print(
        "Successful requests:",
        sum(r["successful"] for r in results),
    )

    print(
        "Reconciled scenarios:",
        sum(r["reconciliation"] for r in results),
        "/",
        len(results),
    )

    print("Output:", output.name)
    print("ANALYSIS:", "PASS" if valid else "REVIEW")

    if not valid:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
