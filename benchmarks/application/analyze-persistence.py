"""Analyze ABBA persistence benchmarks and acceptance criteria."""

import argparse
import csv
import json
import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

baseline = runpy.run_path(str(ROOT / "benchmarks/application/01-async-baseline.py"))

analyzer = runpy.run_path(str(ROOT / "benchmarks/application/analyze-baseline.py"))

percentile = baseline["percentile"]
write_csv = baseline["write_csv"]
load_gpu_samples = analyzer["load_gpu_samples"]
analyze = analyzer["analyze"]


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--profile",
        choices=("pilot", "full"),
        required=True,
    )

    args = parser.parse_args()
    root = args.directory

    summaries = json.loads((root / "summary.json").read_text())

    samples = load_gpu_samples(root / "gpu-telemetry.csv")

    if args.profile == "pilot":
        workloads = ("repeated",)
        concurrency_levels = (1, 16)
        requests = 32
        warmup = 16
    else:
        workloads = ("repeated", "unique")
        concurrency_levels = (1, 2, 4, 8, 16)
        requests = 100
        warmup = 32

    expected_runs = {
        (workload, concurrency, repetition, condition)
        for workload in workloads
        for concurrency in concurrency_levels
        for repetition, condition in enumerate(("A", "B", "B", "A"), start=1)
    }

    actual_runs = {
        (
            row["workload"],
            row["concurrency"],
            row["repetition"],
            row["condition"],
        )
        for row in summaries
    }

    assert actual_runs == expected_runs
    assert len(summaries) == len(expected_runs)

    detailed = []
    grouped = {}

    for row in summaries:
        result = analyze(row, samples)
        condition = row["condition"]

        expected_writes = requests + warmup if condition == "B" else 0

        assert row["requests"] == requests
        assert row["warmup_requests"] == warmup
        assert row["successful"] == requests
        assert row["failed"] == 0
        assert row["database"]["reconciliation"]
        assert row["database"]["actual_writes"] == expected_writes
        assert row["all_uuids_fresh"]
        assert result["reconciliation"]
        assert result["gpu_samples"] > 0

        label = (
            f"{row['workload']}-c{row['concurrency']}-r{row['repetition']}-{condition}"
        )

        with (root / "requests" / f"{label}.csv").open(encoding="utf-8") as stream:
            records = list(csv.DictReader(stream))

        assert len(records) == requests

        assert all(
            item["success"] == "True" and item["status"] == "200" for item in records
        )

        result.update(
            {
                "condition": condition,
                "repetition": row["repetition"],
                "database_writes": expected_writes,
                "database_growth_bytes": (row["database"]["relation_growth_bytes"]),
            }
        )

        detailed.append(result)

        key = (
            row["workload"],
            row["concurrency"],
            condition,
        )

        group = grouped.setdefault(
            key,
            {
                "requests": 0,
                "duration": 0.0,
                "latencies": [],
                "output_tokens": 0,
            },
        )

        group["requests"] += requests
        group["duration"] += row["duration_s"]
        group["output_tokens"] += row["output_tokens"]

        group["latencies"].extend(float(item["http_ms"]) for item in records)

    write_csv(
        root / "consolidated-analysis.csv",
        detailed,
    )

    comparisons = []

    for workload in workloads:
        for concurrency in concurrency_levels:
            a = grouped[(workload, concurrency, "A")]
            b = grouped[(workload, concurrency, "B")]

            throughput_a = a["requests"] / a["duration"]
            throughput_b = b["requests"] / b["duration"]

            regression = (1 - throughput_b / throughput_a) * 100

            p95_a = percentile(a["latencies"], 95)
            p95_b = percentile(b["latencies"], 95)

            p95_increase = (p95_b / p95_a - 1) * 100

            passed = regression <= 5 and p95_increase <= 10

            comparison = {
                "workload": workload,
                "concurrency": concurrency,
                "requests_per_condition": a["requests"],
                "throughput_a": throughput_a,
                "throughput_b": throughput_b,
                "throughput_regression_pct": regression,
                "p50_a_ms": percentile(a["latencies"], 50),
                "p50_b_ms": percentile(b["latencies"], 50),
                "p95_a_ms": p95_a,
                "p95_b_ms": p95_b,
                "p95_increase_pct": p95_increase,
                "p99_a_ms": percentile(a["latencies"], 99),
                "p99_b_ms": percentile(b["latencies"], 99),
                "output_tokens_a": a["output_tokens"],
                "output_tokens_b": b["output_tokens"],
                "performance_pass": passed,
            }

            comparisons.append(comparison)

            print(
                f"{workload.upper()} C{concurrency}: "
                f"throughput regression={regression:.3f}% | "
                f"P95 increase={p95_increase:.3f}% | "
                f"{'PASS' if passed else 'REVIEW'}"
            )

    write_csv(root / "comparison.csv", comparisons)

    print("\n=== VALIDATION ===")

    print("Validated runs:", len(detailed))
    print("GPU telemetry samples:", len(samples))

    print(
        "Measured requests:",
        sum(row["requests"] for row in summaries),
    )

    print(
        "Database writes:",
        sum(row["database_writes"] for row in detailed),
    )

    print("DATA INTEGRITY: PASS")
    print("INFERENCE RECONCILIATION: PASS")
    print("GPU TELEMETRY: PASS")

    passed = all(row["performance_pass"] for row in comparisons)

    print(
        "PERFORMANCE TARGETS:",
        "PASS" if passed else "REVIEW",
    )

    if not passed:
        raise SystemExit(2)

    print("PERSISTENCE BENCHMARK ANALYSIS: PASS")


if __name__ == "__main__":
    main()
