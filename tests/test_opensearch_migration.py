"""Verify the migration launcher keeps the web service stopped and uses isolated CLI execution."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class OpenSearchMigrationTests(unittest.TestCase):
    def invoke(self, running, *arguments):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            docker = directory / "docker"
            docker.write_text(
                "#!/bin/sh\n"
                'printf "%s\\n" "$*" >> "$MIGRATION_TEST_LOG"\n'
                'if [ "$2" = ps ] && [ "$MIGRATION_TEST_RUNNING" = 1 ]; then\n'
                "  echo web-container-id\n"
                "fi\n"
            )
            docker.chmod(0o755)
            log = directory / "docker.log"
            environment = dict(os.environ)
            environment.update(
                PATH=f"{directory}:/usr/bin:/bin",
                MIGRATION_TEST_LOG=str(log),
                MIGRATION_TEST_RUNNING=str(int(running)),
            )
            result = subprocess.run(
                ["/bin/bash", str(ROOT / "tools/migrate-opensearch-indexes.sh"), *arguments],
                env=environment,
                capture_output=True,
                text=True,
                check=False,
            )
            return result, log.read_text()

    def test_rebuild_refuses_running_web_and_jobs(self):
        for flag in ("--rebuild", "--rebuild=true"):
            with self.subTest(flag=flag):
                result, log = self.invoke(True, flag, "--confirm-cluster", "test-uuid")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Stop the mediawiki service", result.stderr)
                self.assertNotIn("compose run", log)

    def test_read_only_preflight_can_run_while_web_is_up(self):
        result, log = self.invoke(True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("compose ps", log)
        self.assertIn("run --rm --no-deps --user www-data --entrypoint php", log)
        self.assertIn("migrate-opensearch.php:/tmp/migrate-opensearch.php:ro", log)
        self.assertNotIn("--rebuild", log)
        self.assertNotIn("--service-ports", log)

    def test_stopped_web_uses_the_same_deployment_and_forwards_cluster_confirmation(self):
        result, log = self.invoke(False, "--rebuild", "--confirm-cluster", "test-uuid")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("compose ps --status running -q mediawiki", log)
        self.assertIn("--rebuild --confirm-cluster test-uuid", log)
        # Explicit -f/-p/--env-file overrides here could silently choose a different deployment.
        self.assertNotIn("--project-name", log)
        self.assertNotIn("--env-file", log)


if __name__ == "__main__":
    unittest.main()
