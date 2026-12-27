"""Exercise the setup overlay and custom-directory handover with disposable resources."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
from urllib.request import urlopen
import uuid

from stack import ROOT


def check_missing_admin_password(directory, environment):
    rejected = subprocess.run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "--user",
            "www-data",
            "-e",
            "MW_ADMIN_PASS=",
            "mediawiki",
            "/usr/local/bin/mw-default-setup.sh",
        ],
        cwd=directory,
        env=environment,
        capture_output=True,
        check=False,
    )
    if rejected.returncode == 0 or b"Missing secret: mw_admin_pass" not in rejected.stderr:
        raise RuntimeError("Setup lifecycle: missing administrator password was not refused")


def check_setup_lifecycle(images, reports, use_secrets=False):
    reports = Path(reports)
    reports.mkdir(parents=True, exist_ok=True)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    token = uuid.uuid4().hex[:8]
    environment = {
        key: value for key, value in os.environ.items() if key in ("PATH", "HOME", "TMPDIR")
    }
    # Never inherit a deployment's project, overlays, profiles or passwords.
    environment["COMPOSE_PROJECT_NAME"] = f"mw-setup-{token}"
    environment["COMPOSE_PROFILES"] = ""
    with tempfile.TemporaryDirectory(prefix="mediawiki-setup-") as temporary:
        directory = Path(temporary)
        for name in (
            "compose.yml",
            "compose.setup.yml",
            "compose.config.yml",
            "compose.secrets.yml",
        ):
            shutil.copyfile(ROOT / name, directory / name)
        local = (ROOT / "compose.local.yml.example").read_text()
        for line in (
            "environment:",
            "  MW_CONFIG_FILE: ${MW_CONFIG_FILE}",
            "volumes:",
            "  - ./data/mediawiki/conf/mw_local_settings:/var/www/html/conf/:rw",
        ):
            local = local.replace(f"    # {line}\n", f"    {line}\n", 1)
        (directory / "compose.local.yml").write_text(local)
        fixture = (ROOT / "tests/e2e.env").read_text()
        fixture += (
            f"\nPROJECT_NAME=s{token}\nMW_HTTP_PORT={port}\n"
            f"MW_SERVER_URL=http://localhost:{port}\nCLAMAV_ENABLED=false\n"
            "MW_AUTO_UPDATE=true\nMW_JOBS_CRON=true\n"
            "COMPOSE_FILE=compose.yml:compose.setup.yml:compose.test-local.yml\n"
        )
        if use_secrets:
            root_password = next(
                line.split("=", 1)[1]
                for line in fixture.splitlines()
                if line.startswith("MARIADB_ROOT_PASSWORD=")
            )
            fixture = fixture.replace(
                ":compose.test-local.yml\n", ":compose.test-local.yml:compose.secrets.yml\n"
            )
            secret_directory = directory / "secrets"
            secret_directory.mkdir(mode=0o700)
            # Public, disposable fixture values only. Real deployments arrange reader permissions.
            for name, value in {
                "mariadb_root_password": root_password,
                "mw_db_pass": "w1k1pass",
                "mw_admin_pass": "SetupFixturePass123",
                "mw_wanda_openai_api_key": "fixture",
                "memcachephp_admin_pass": "supersecret",
            }.items():
                (secret_directory / name).write_text(value)
        (directory / ".env").write_text(fixture)
        (directory / ".env.mwsetup").write_text(
            "MW_LANG=de\nMW_ADMIN_USER=Admin\nMW_ADMIN_PASS=SetupFixturePass123\n"
        )
        override = "services:\n"
        for name in ("mediawiki", "memcachephp"):
            override += (
                f"  {name}:\n    image: {json.dumps(images[name])}\n    pull_policy: never\n"
            )
            if name == "mediawiki":
                override += f'    ports: !override\n      - "127.0.0.1:{port}:80"\n'
        (directory / "compose.test-local.yml").write_text(override)
        settings_dir = directory / "data/mediawiki/conf"
        (settings_dir / "mw_local_settings").mkdir(parents=True)
        # A separate old configuration must never be selected or overwritten by handover.
        legacy_settings = settings_dir / "LocalSettings.php"
        legacy_contents = b'<?php throw new RuntimeException("Wrong configuration mount");\n'
        legacy_settings.write_bytes(legacy_contents)

        def run(*arguments, **kwargs):
            return subprocess.run(
                ["docker", "compose", *arguments],
                cwd=directory,
                env=environment,
                check=True,
                **kwargs,
            )

        def check_api():
            url = f"http://localhost:{port}/api.php?action=query&meta=siteinfo&format=json"
            with urlopen(url, timeout=30) as response:
                info = json.load(response)
            if info.get("query", {}).get("general", {}).get("sitename") != "Wiki CI":
                raise RuntimeError("Setup lifecycle: wrong site information")

        try:
            run(
                "run",
                "--rm",
                "--no-deps",
                "--user",
                "root",
                "--entrypoint",
                "sh",
                "mediawiki",
                "-c",
                "chown www-data:www-data /var/www/html/conf && chmod 750 /var/www/html/conf",
            )
            run("up", "-d", "--no-build")
            if not use_secrets:
                check_missing_admin_password(directory, environment)
            else:
                run(
                    "exec",
                    "-T",
                    "mediawiki",
                    "sh",
                    "-c",
                    'test -z "${MW_DB_PASS:-}" && test -z "${MW_ADMIN_PASS:-}" && '
                    "test ! -e /run/secrets/mariadb_root_password && test -r /run/secrets/mw_db_pass",
                )
            run(
                "exec",
                "-T",
                "--user",
                "www-data",
                "mediawiki",
                "/usr/local/bin/mw-default-setup.sh",
            )
            run("up", "-d", "--no-build", "--wait", "--wait-timeout", "180")
            check_api()
            expected_hash = run(
                "exec",
                "-T",
                "mediawiki",
                "sha256sum",
                "/var/www/html/conf/LocalSettings.php",
                capture_output=True,
                text=True,
            ).stdout.split()[0]
            # The documented local override uses the generated directory in place.
            run(
                "exec",
                "-T",
                "--user",
                "www-data",
                "mediawiki",
                "chmod",
                "640",
                "/var/www/html/conf/LocalSettings.php",
            )
            run("stop", "mediawiki")
            (directory / ".env").write_text(
                fixture.replace(":compose.setup.yml:", ":compose.local.yml:")
            )
            run(
                "up",
                "-d",
                "--no-build",
                "--no-deps",
                "--force-recreate",
                "--wait",
                "--wait-timeout",
                "180",
                "mediawiki",
            )
            check_api()
            run(
                "exec",
                "-T",
                "--user",
                "www-data",
                "mediawiki",
                "sh",
                "-c",
                'test -r "$MW_CONFIG_FILE" && test -w "$MW_CONFIG_FILE" && '
                'test -z "${MW_ADMIN_PASS:-}" && '
                "grep -q runJobs /etc/cron.d/mediawiki",
            )
            actual_hash = run(
                "exec",
                "-T",
                "mediawiki",
                "sha256sum",
                "/var/www/html/conf/LocalSettings.php",
                capture_output=True,
                text=True,
            ).stdout.split()[0]
            if actual_hash != expected_hash:
                raise RuntimeError("Setup lifecycle: configuration changed during handover")
            if (
                hashlib.sha256(legacy_settings.read_bytes()).digest()
                != hashlib.sha256(legacy_contents).digest()
            ):
                raise RuntimeError("Setup lifecycle: legacy settings were overwritten")
            run(
                "exec",
                "-T",
                "--user",
                "www-data",
                "mediawiki",
                "php",
                "maintenance/run.php",
                "runJobs",
                "--maxjobs=1",
            )
            print(
                f"PASS setup lifecycle ({'secrets' if use_secrets else 'environment'}): empty install, credentials, web/API, persistent settings, "
                "custom-directory handover, schema update and jobs",
                flush=True,
            )
        finally:
            with (reports / "compose.log").open("w") as output:
                subprocess.run(
                    ["docker", "compose", "logs", "--no-color", "--tail", "100"],
                    cwd=directory,
                    env=environment,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    check=False,
                )
            try:
                # Restore host ownership of this test's bind directory for Linux cleanup.
                run(
                    "run",
                    "--rm",
                    "--no-deps",
                    "--user",
                    "root",
                    "--entrypoint",
                    "sh",
                    "-v",
                    f"{settings_dir}:/setup-cleanup",
                    "mediawiki",
                    "-c",
                    f"chown -R {os.getuid()}:{os.getgid()} /setup-cleanup",
                )
            finally:
                run("down", "--volumes", "--remove-orphans", "--timeout", "20")
