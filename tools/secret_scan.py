#!/usr/bin/env python3
"""Scan committed changes or complete history without publishing secret values."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


class ScanError(Exception):
    """An incomplete scan must never count as a successful security check."""


def git(directory, *arguments):
    result = subprocess.run(
        ["git", *arguments], cwd=directory, capture_output=True, text=True, check=False
    )
    if result.returncode:
        raise ScanError(
            "Git metadata is unavailable; fetch complete history and the requested commits"
        )
    return result.stdout.strip()


def commit(directory, value):
    if not re.fullmatch(r"[a-fA-F0-9]{40}|[a-fA-F0-9]{64}", value or ""):
        raise ScanError("Commit inputs must be full hexadecimal SHAs")
    return git(directory, "rev-parse", "--verify", f"{value}^{{commit}}")


def scan(directory, mode, base, head, report, binary=None):
    """Keep raw output private and export only finding locations, never matched text."""
    directory = Path(directory).resolve()
    report = Path(report).resolve()
    report.parent.mkdir(parents=True, exist_ok=True)
    # Remove stale evidence before validation, including a failed/no-op scan.
    report.unlink(missing_ok=True)
    evidence = {"mode": mode, "status": "error", "findings": []}
    try:
        if git(directory, "rev-parse", "--is-shallow-repository") != "false":
            raise ScanError("Shallow checkout refused; use fetch-depth: 0")
        resolved_head = commit(directory, head or git(directory, "rev-parse", "HEAD"))
        evidence["head"] = resolved_head
        if mode == "history" or (base and set(base) == {"0"}):
            options = "--all --full-history -m"
            evidence["scope"] = "all reachable refs, including merge changes"
        else:
            resolved_base = commit(directory, base)
            evidence["base"] = resolved_base
            options = f"--full-history -m {resolved_base}..{resolved_head}"
            evidence["scope"] = "changed commits, including merge changes"
        with tempfile.TemporaryDirectory(prefix="mediawiki-secret-scan-") as temporary:
            raw_report = Path(temporary) / "raw.json"
            # mkstemp-style private files before Gitleaks opens its report.
            raw_report.touch(mode=0o600)
            command = [
                str(binary or ROOT / ".lint-tools/bin/gitleaks"),
                "git",
                str(directory),
                "--config",
                str(ROOT / ".gitleaks.toml"),
                "--gitleaks-ignore-path",
                str(ROOT / ".gitleaksignore"),
                "--ignore-gitleaks-allow",
                "--redact=100",
                "--no-banner",
                "--no-color",
                "--log-level=error",
                "--exit-code=1",
                "--timeout=600",
                "--report-format=json",
                f"--report-path={raw_report}",
                f"--log-opts={options}",
            ]
            result = subprocess.run(command, capture_output=True, check=False, timeout=660)
            # Never forward stdout/stderr: even a Git/config error could quote sensitive data.
            if result.returncode not in (0, 1):
                raise ScanError(
                    "Gitleaks failed; check the pinned tool, configuration and checkout"
                )
            try:
                findings = json.loads(raw_report.read_text())
            except (OSError, ValueError) as error:
                raise ScanError("Gitleaks produced no valid JSON evidence") from error
            if not isinstance(findings, list) or bool(findings) != (result.returncode == 1):
                raise ScanError("Gitleaks result and report disagree")
            for finding in findings:
                # Deliberately omit Match, Secret, commit messages and author metadata.
                evidence["findings"].append(
                    {
                        "rule": finding["RuleID"],
                        "file": finding["File"],
                        "line": finding["StartLine"],
                        "commit": finding["Commit"],
                    }
                )
        evidence["status"] = "findings" if findings else "clean"
        print(f"Secret scan ({mode}): {len(findings)} finding(s); metadata-only report written")
        return int(bool(findings))
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        raise ScanError(
            "Secret scanner could not complete; no successful result was recorded"
        ) from error
    finally:
        descriptor = os.open(report, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as output:
            json.dump(evidence, output, indent=2)
            output.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("changes", "history"), required=True)
    parser.add_argument(
        "--base", help="Full base SHA; required for changes (zero SHA scans all refs)"
    )
    parser.add_argument("--head", help="Full head SHA; defaults to HEAD")
    parser.add_argument("--report", type=Path, default=ROOT / ".test-reports/secrets/report.json")
    args = parser.parse_args()
    try:
        return scan(ROOT, args.mode, args.base, args.head, args.report)
    except ScanError as error:
        print(f"Secret scan failed: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
