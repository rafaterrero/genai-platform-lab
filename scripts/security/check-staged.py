#!/usr/bin/env python3

"""Validate the exact Git index contents before committing."""

import os
import re
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
IMAGE = "ghcr.io/gitleaks/gitleaks:v8.30.1"


def git(*args):
    return subprocess.check_output(
        ["git", "-C", str(ROOT), *args]
    )


def main():
    privacy = runpy.run_path(
        str(ROOT / "scripts/security/check-privacy.py")
    )

    inspect_line = privacy["inspect_line"]
    private_terms = privacy["load_private_terms"]()

    if not private_terms:
        print("FAIL: private rules unavailable")
        return 1

    entries = git(
        "ls-files", "--stage", "-z"
    ).split(b"\0")

    scanned = 0
    findings = 0

    with tempfile.TemporaryDirectory(
        prefix="genai-security-"
    ) as tmp:

        snapshot = Path(tmp)

        print("=== STAGED PRIVACY VALIDATION ===")

        for entry in entries:
            if not entry:
                continue

            metadata, raw_name = entry.split(b"\t", 1)
            mode, oid, stage = metadata.decode().split()
            name = raw_name.decode("utf-8")

            if stage != "0":
                print("FAIL: unresolved Git index entry")
                return 1

            if mode not in {"100644", "100755"}:
                print("FAIL: unsupported Git object type")
                return 1

            relative = Path(name)

            if relative.is_absolute() or ".." in relative.parts:
                print("FAIL: invalid repository path")
                return 1

            if inspect_line(name, private_terms):
                print("FAIL: sensitive filename")
                findings += 1
                continue

            content = git("cat-file", "blob", oid)

            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError:
                print("FAIL: non-UTF-8 file requires review")
                findings += 1
                continue

            scanned += 1

            for number, line in enumerate(
                text.splitlines(), start=1
            ):
                for finding in sorted(
                    inspect_line(line, private_terms)
                ):
                    print(f"FAIL: {name}:{number} | {finding}")
                    findings += 1

            target = snapshot / relative
            target.parent.mkdir(
                parents=True, exist_ok=True
            )
            target.write_bytes(content)

        print(f"Files scanned: {scanned}")
        print(f"Findings: {findings}")

        if findings or scanned == 0:
            print("STAGED PRIVACY VALIDATION: FAIL")
            return 1

        print("STAGED PRIVACY VALIDATION: PASS")

        config = snapshot / ".gitleaks.toml"

        if not config.is_file():
            print("FAIL: staged Gitleaks configuration missing")
            return 1

        print("\n=== STAGED SECRET DETECTION ===")

        result = subprocess.run(
            [
                "docker", "run", "--rm",
                "--pull=never",
                "--network", "none",
                "--read-only",
                "--user", f"{os.getuid()}:{os.getgid()}",
                "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges",
                "-v", f"{snapshot}:/repo:ro",
                IMAGE,
                "dir", "/repo",
                "--config", "/repo/.gitleaks.toml",
                "--redact=100",
                "--no-banner",
                "--exit-code", "23",
            ],
            capture_output=True,
            text=True,
        )

        output = result.stdout + result.stderr

        # Avoid publishing scanner paths or finding details.
        incomplete = re.search(
            r"permission denied|skipping directory|skipping file",
            output,
            re.IGNORECASE,
        )

        non_empty = re.search(
            r"scanned ~?[1-9][0-9.,]* bytes",
            output,
        )

        if result.returncode != 0:
            print(
                "STAGED SECRET DETECTION: FAIL "
                f"(exit {result.returncode})"
            )
            return 1

        if incomplete or not non_empty:
            print("FAIL: scan completeness not verified")
            return 1

        print("STAGED SECRET DETECTION: PASS")

    print("\nSECURITY GATE: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
