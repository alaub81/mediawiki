"""Check real Apache startup, cron execution and shutdown without a wiki database."""

import argparse
from pathlib import Path
import subprocess
import tempfile
import time
import uuid

from stack import ROOT


def docker(*arguments):
    result = subprocess.run(["docker", *arguments], capture_output=True, text=True, check=True)
    return result.stdout.strip()


def wait_for(check, description):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            if check():
                return
        except subprocess.CalledProcessError:
            pass
        time.sleep(0.25)
    raise RuntimeError(f"Image startup: timed out waiting for {description}")


def container_logs(name):
    return subprocess.run(
        ["docker", "logs", name],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    ).stdout


def check_image_startup(images, reports):
    reports = Path(reports)
    reports.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mediawiki-cron-probe-") as temporary:
        probe = Path(temporary).resolve() / "cron-probe.sh"
        probe.write_text(
            "#!/bin/sh\nexec runuser -u www-data -- sh -c 'printf cron-ok > /tmp/startup-cron-ok'\n"
        )
        probe.chmod(0o755)
        for service, image in images.items():
            name = f"mw-startup-{service}-{uuid.uuid4().hex[:8]}"
            created = False
            try:
                arguments = ["run", "-d", "--name", name, "--network", "none"]
                if service == "mediawiki":
                    # The normal entrypoint schedules a harmless fixture instead of search work.
                    arguments += [
                        "--mount",
                        f"type=bind,source={probe},target=/usr/local/bin/update-cirrussearch-index.sh,readonly",
                    ]
                    for key, value in {
                        "MW_AUTO_UPDATE": "false",
                        "MW_JOBS_CRON": "false",
                        "MW_SITEMAP_GENERATION": "false",
                        "MW_ROTTENLINKS_GENERATION": "false",
                        "MW_CS_INDEX_UPDATE": "true",
                        "MW_CS_INDEX_RUN_ON_START": "false",
                        "MW_CS_INDEX_CRON": "*/2 * * * * * *",
                    }.items():
                        arguments += ["-e", f"{key}={value}"]
                docker(*arguments, image)
                created = True
                docker(
                    "exec",
                    name,
                    "sh",
                    "-c",
                    "mkdir -p /var/www/html/startup-check && "
                    "printf ready > /var/www/html/startup-check/index.txt",
                )
                wait_for(
                    lambda: (
                        docker(
                            "exec",
                            name,
                            "curl",
                            "-fsS",
                            "--max-time",
                            "2",
                            "http://127.0.0.1/startup-check/index.txt",
                        )
                        == "ready"
                    ),
                    f"{service} HTTP response",
                )
                if docker("exec", name, "cat", "/proc/1/comm") != "apache2":
                    raise RuntimeError(f"Image startup: {service} no longer runs Apache as PID 1")
                syntax = subprocess.run(
                    ["docker", "exec", name, "apache2ctl", "-t"],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                ).stdout
                if "AH00558" in syntax or "Syntax OK" not in syntax:
                    raise RuntimeError(f"Image startup: {service} Apache config validation failed")
                headers = docker(
                    "exec",
                    name,
                    "curl",
                    "-sS",
                    "--max-time",
                    "2",
                    "-I",
                    "-H",
                    "Host: startup.example.invalid:18080",
                    "http://127.0.0.1/startup-check",
                )
                if "Location: http://startup.example.invalid:18080/startup-check/" not in headers:
                    raise RuntimeError(
                        f"Image startup: {service} redirect lost the request host/port"
                    )
                if service == "mediawiki":
                    wait_for(
                        lambda: docker("exec", name, "cat", "/tmp/startup-cron-ok") == "cron-ok",
                        "a real Supercronic job",
                    )
                    if (
                        docker("exec", name, "stat", "-c", "%U", "/tmp/startup-cron-ok")
                        != "www-data"
                    ):
                        raise RuntimeError("Image startup: cron fixture did not run as www-data")
                    wait_for(
                        lambda: '"msg":"job succeeded"' in container_logs(name),
                        "successful cron completion",
                    )
                docker("stop", "--time", "10", name)
                if docker("inspect", name, "--format", "{{.State.ExitCode}}") != "0":
                    raise RuntimeError(f"Image startup: {service} did not stop cleanly")
                logs = container_logs(name)
                if "AH00558" in logs or "process reaping disabled, not pid 1" in logs:
                    raise RuntimeError(
                        f"Image startup: {service} still logs a targeted startup warning"
                    )
                if service == "mediawiki" and '"msg":"job succeeded"' not in logs:
                    raise RuntimeError("Image startup: cron fixture has no successful completion")
                print(
                    f"PASS {service}: warning-free startup, request-host redirect and clean shutdown"
                )
            finally:
                if created:
                    with (reports / f"{service}.log").open("w") as output:
                        subprocess.run(
                            ["docker", "logs", name],
                            stdout=output,
                            stderr=subprocess.STDOUT,
                            check=False,
                        )
                    subprocess.run(
                        ["docker", "rm", "-f", "-v", name],
                        stdout=subprocess.DEVNULL,
                        check=False,
                    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mediawiki-image", required=True)
    parser.add_argument("--memcachephp-image", required=True)
    parser.add_argument("--reports", type=Path, default=ROOT / ".test-reports/startup")
    args = parser.parse_args()
    check_image_startup(
        {"mediawiki": args.mediawiki_image, "memcachephp": args.memcachephp_image}, args.reports
    )


if __name__ == "__main__":
    main()
