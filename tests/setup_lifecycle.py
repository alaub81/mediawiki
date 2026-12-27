"""Exercise the setup overlay and read-only handover with disposable resources."""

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


def check_setup_lifecycle(images, reports):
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
        for name in ("compose.yml", "compose.setup.yml", "compose.config.yml"):
            shutil.copyfile(ROOT / name, directory / name)
        fixture = (ROOT / "tests/e2e.env").read_text()
        fixture += (
            f"\nPROJECT_NAME=s{token}\nMW_HTTP_PORT={port}\n"
            f"MW_SERVER_URL=http://localhost:{port}\nCLAMAV_ENABLED=false\n"
            "MW_AUTO_UPDATE=true\nMW_JOBS_CRON=true\n"
            "COMPOSE_FILE=compose.yml:compose.setup.yml:compose.test-local.yml\n"
        )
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
                raise RuntimeError(
                    "Setup lifecycle: missing administrator password was not refused"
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
            contents = run(
                "exec",
                "-T",
                "mediawiki",
                "cat",
                "/var/www/html/conf/LocalSettings.php",
                capture_output=True,
            ).stdout
            expected_hash = hashlib.sha256(contents).hexdigest()
            # Exclusive creation models the documented handover; never overwrite existing settings.
            normal_settings = settings_dir / "LocalSettings.php"
            with normal_settings.open("xb") as output:
                output.write(contents)
            run(
                "run",
                "--rm",
                "--no-deps",
                "--user",
                "root",
                "--entrypoint",
                "sh",
                "-v",
                "./data/mediawiki/conf/LocalSettings.php:/setup-config",
                "mediawiki",
                "-c",
                "chown www-data:www-data /setup-config && chmod 640 /setup-config",
            )
            run("stop", "mediawiki")
            (directory / ".env").write_text(
                fixture.replace(":compose.setup.yml:", ":compose.config.yml:")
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
                "test -r LocalSettings.php && ! test -w LocalSettings.php && "
                'test -z "${MW_ADMIN_PASS:-}" && '
                "grep -q runJobs /etc/cron.d/mediawiki",
            )
            actual_hash = run(
                "exec",
                "-T",
                "mediawiki",
                "sha256sum",
                "LocalSettings.php",
                capture_output=True,
                text=True,
            ).stdout.split()[0]
            if actual_hash != expected_hash:
                raise RuntimeError("Setup lifecycle: configuration changed during handover")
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
                "PASS setup lifecycle: empty install, required password, web/API, persistent settings, "
                "read-only handover, schema update and jobs",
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
