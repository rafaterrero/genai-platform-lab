"""Evaluate container vulnerability scan results."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()

    parser.add_argument("report", type=Path)

    parser.add_argument(
        "--profile",
        choices=("python", "os"),
        default="python",
    )

    args = parser.parse_args()

    report = json.loads(args.report.read_text(encoding="utf-8"))

    print("Security profile:", args.profile)

    results = report.get("Results") or []

    if not any(result.get("Class") == "os-pkgs" for result in results):
        raise RuntimeError("Missing operating system scan")

    if args.profile == "python" and not any(
        result.get("Type") == "python-pkg" for result in results
    ):
        raise RuntimeError("Missing Python package scan")

    findings = [
        vulnerability
        for result in results
        for vulnerability in result.get("Vulnerabilities") or []
    ]

    counts = Counter(item["Severity"] for item in findings)

    fixable = [item for item in findings if item.get("FixedVersion")]

    blockers = [
        item
        for item in findings
        if item["Severity"] == "CRITICAL"
        or (item["Severity"] == "HIGH" and item.get("FixedVersion"))
    ]

    print("\n=== VULNERABILITY SUMMARY ===")
    print("Total findings:", len(findings))
    print(
        "Unique vulnerability IDs:",
        len({item["VulnerabilityID"] for item in findings}),
    )

    for severity in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"):
        print(f"{severity}: {counts[severity]}")

    print("Available fixes:", len(fixable))

    for item in fixable:
        print(
            item["Severity"],
            item["VulnerabilityID"],
            item["PkgName"],
            item["InstalledVersion"],
            "->",
            item["FixedVersion"],
        )

    print("\n=== RESIDUAL HIGH FINDINGS ===")

    high_packages = Counter(
        item["PkgName"] for item in findings if item["Severity"] == "HIGH"
    )

    for package, count in high_packages.most_common():
        print(f"{package}: {count}")

    print("\n=== SECURITY GATE ===")
    print("Blocking findings:", len(blockers))

    for item in blockers:
        print(
            item["Severity"],
            item["VulnerabilityID"],
            item["PkgName"],
        )

    print(
        "SECURITY GATE:",
        "FAIL" if blockers else "PASS",
    )

    return 1 if blockers else 0


if __name__ == "__main__":
    sys.exit(main())
