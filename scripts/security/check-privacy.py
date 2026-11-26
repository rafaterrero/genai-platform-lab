#!/usr/bin/env python3

"""Validate repository content against privacy rules."""

import ipaddress
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]

IPV4_PATTERN = re.compile(
    r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])"
)

IPV6_PATTERN = re.compile(
    r"(?<![\w:])(?:[0-9a-fA-F]{0,4}:){2,7}"
    r"[0-9a-fA-F]{0,4}(?![\w:])"
)

EMAIL_PATTERN = re.compile(
    r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}"
)

PATH_PATTERN = re.compile(
    r"/(?:home|Users)/[^/\s\"']+"
)

ALLOWED_IPS = {
    "127.0.0.1",
    "0.0.0.0",
    "::1",
    "::",
}


def git(*args):
    return subprocess.check_output(
        ["git", "-C", str(ROOT), *args]
    )


def load_private_terms():
    path = Path(
        git(
            "rev-parse",
            "--path-format=absolute",
            "--git-path",
            "info/privacy-denylist",
        ).decode().strip()
    )

    if not path.exists():
        return []

    return [
        line.strip().casefold()
        for line in path.read_text().splitlines()
        if line.strip()
        and not line.lstrip().startswith("#")
    ]


def repository_files():
    output = git(
        "ls-files",
        "--cached",
        "--others",
        "--exclude-standard",
        "-z",
    )

    return sorted({
        name
        for name in output.decode().split("\0")
        if name
    })


def inspect_line(line, private_terms):
    findings = set()

    for pattern in (IPV4_PATTERN, IPV6_PATTERN):
        for match in pattern.finditer(line):
            candidate = match.group()

            try:
                address = ipaddress.ip_address(candidate)
            except ValueError:
                continue

            if str(address) not in ALLOWED_IPS:
                findings.add("IP_ADDRESS")

    if EMAIL_PATTERN.search(line):
        findings.add("EMAIL_ADDRESS")

    if PATH_PATTERN.search(line):
        findings.add("PERSONAL_PATH")

    normalized = line.casefold()

    for term in private_terms:
        if term in normalized:
            findings.add("PRIVATE_IDENTIFIER")

    return findings


def main():
    private_terms = load_private_terms()
    findings = 0
    scanned = 0

    print("=== PRIVACY VALIDATION ===")
    print(f"Private rules loaded: {len(private_terms)}")

    for name in repository_files():
        path = ROOT / name

        if path.is_symlink():
            print("FAIL: symbolic link detected")
            findings += 1
            continue

        if not path.is_file():
            continue

        filename_findings = inspect_line(
            name, private_terms
        )

        if filename_findings:
            print(
                "FAIL: sensitive filename | "
                + ", ".join(sorted(filename_findings))
            )
            findings += 1
            continue

        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            print(f"REVIEW: {name} | non-UTF-8 file")
            findings += 1
            continue

        scanned += 1

        for number, line in enumerate(
            content.splitlines(), start=1
        ):
            for finding in sorted(
                inspect_line(line, private_terms)
            ):
                print(f"FAIL: {name}:{number} | {finding}")
                findings += 1

    print(f"Files scanned: {scanned}")
    print(f"Findings: {findings}")

    if findings:
        print("PRIVACY VALIDATION: FAIL")
        return 1

    print("PRIVACY VALIDATION: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
