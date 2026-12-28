"""Exercise real secret detection, commit scope, redaction and fail-closed behavior."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import yaml

from secret_scan import ROOT, ScanError, scan


class SecretScanTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="mediawiki-secret-test-")
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.repository = self.directory / "repository"
        self.repository.mkdir()
        self.report = self.directory / "report.json"
        self.git("init", "-q")
        self.git("config", "user.name", "Secret scan fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "core.hooksPath", "/dev/null")
        self.save("README.md", "Public fixture\n")
        self.base = self.git("rev-parse", "HEAD")
        # Synthetic hex fixture with stable entropy and no Gitleaks stopwords.
        # Assemble short chunks so the fixture definition is not itself a finding.
        self.secret = "".join(("01234567", "89abcdef", "fedcba98", "76543210"))

    def git(self, *arguments):
        return subprocess.check_output(
            ["git", *arguments], cwd=self.repository, stderr=subprocess.DEVNULL, text=True
        ).strip()

    def save(self, name, content):
        path = self.repository / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        self.git("add", "--", name)
        self.git("commit", "-q", "-m", "Disposable fixture")
        return self.git("rev-parse", "HEAD")

    def run_scan(self, mode="changes", base=None, **kwargs):
        output = io.StringIO()
        with redirect_stdout(output):
            result = scan(self.repository, mode, base or self.base, None, self.report, **kwargs)
        self.assertNotIn(self.secret, output.getvalue())
        self.assertNotIn(self.secret, self.report.read_text())
        self.assertEqual(self.report.stat().st_mode & 0o777, 0o600)
        return result, json.loads(self.report.read_text())

    def test_removed_secret_still_fails_changed_commit_scan_without_exporting_values(self):
        self.save("credentials.txt", f'api_key = "{self.secret}"\n')
        self.save("credentials.txt", "Removed\n")
        result, evidence = self.run_scan()
        self.assertEqual(result, 1)
        self.assertEqual(evidence["status"], "findings")
        self.assertTrue(evidence["findings"])
        self.assertEqual(set(evidence["findings"][0]), {"rule", "file", "line", "commit"})

    def test_changes_exclude_old_findings_but_full_history_includes_other_refs(self):
        self.git("checkout", "-q", "-b", "historical-fixture")
        self.save("credentials.txt", f'api_key = "{self.secret}"\n')
        self.git("checkout", "-q", "--detach", self.base)
        self.save("README.md", "Harmless edit\n")
        self.assertEqual(self.run_scan()[0], 0)
        self.assertEqual(self.run_scan("history")[0], 1)
        self.assertEqual(self.run_scan(base="0" * 40)[0], 1)

    def test_clean_empty_range_is_successful_and_ignored_local_files_are_not_scanned(self):
        (self.repository / ".env").write_text(f'api_key = "{self.secret}"\n')
        result, evidence = self.run_scan()
        self.assertEqual(result, 0)
        self.assertEqual(evidence["findings"], [])

    def test_secret_introduced_only_by_merge_is_detected(self):
        self.git("checkout", "-q", "-b", "side")
        self.save("side.txt", "Harmless side branch\n")
        self.git("checkout", "-q", "--detach", self.base)
        before_merge = self.save("main.txt", "Harmless main branch\n")
        self.git("merge", "--no-commit", "--no-ff", "side")
        self.save("credentials.txt", f'api_key = "{self.secret}"\n')
        self.assertEqual(self.run_scan(base=before_merge)[0], 1)

    def test_placeholder_exception_does_not_hide_real_keys_in_the_same_path(self):
        self.save(".env.example", "MW_OATH_SECRET_KEY=GENERATE_YOUR_OWN_KEY_WITH_OPENSSL\n")
        self.assertEqual(self.run_scan()[0], 0)
        self.save(".env.example", f'api_key = "{self.secret}"\n')
        self.assertEqual(self.run_scan()[0], 1)

    def test_shallow_missing_base_and_technical_failures_never_pass(self):
        for base in ("f" * 40, "--all", ""):
            with self.subTest(base=base), self.assertRaises(ScanError):
                scan(self.repository, "changes", base, None, self.report)
            self.assertEqual(json.loads(self.report.read_text())["status"], "error")
        with self.assertRaises(ScanError):
            self.run_scan(binary=self.directory / "missing-scanner")
        self.git(
            "clone", "-q", "--depth", "1", self.repository.as_uri(), str(self.directory / "shallow")
        )
        with self.assertRaisesRegex(ScanError, "Shallow"):
            scan(self.directory / "shallow", "history", None, None, self.report)

    def test_malformed_and_inconsistent_reports_fail_without_replaying_tool_output(self):
        def fake_run(command, **kwargs):
            if command[0] == "git":
                return original(command, **kwargs)
            report_path = next(
                item.split("=", 1)[1] for item in command if item.startswith("--report-path=")
            )
            Path(report_path).write_text("[]")
            return subprocess.CompletedProcess(
                command, 1, self.secret.encode(), self.secret.encode()
            )

        original = subprocess.run
        with (
            patch("secret_scan.subprocess.run", side_effect=fake_run),
            self.assertRaises(ScanError),
        ):
            self.run_scan()


class SecretWorkflowTests(unittest.TestCase):
    def test_secret_check_is_required_even_when_images_are_skipped(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())
        jobs = workflow["jobs"]
        self.assertIn("secrets", jobs["ci_result"]["needs"])
        self.assertEqual(jobs["ci_result"]["if"], "always()")
        self.assertNotIn("if", jobs["secrets"])
        self.assertIn('[[ "$SECRET_RESULT" == success ]]', jobs["ci_result"]["steps"][0]["run"])
        history = yaml.safe_load((ROOT / ".github/workflows/secret-history.yml").read_text())
        triggers = history.get("on", history.get(True))
        self.assertIn("workflow_dispatch", triggers)
        self.assertEqual(triggers["schedule"][0]["cron"], "17 4 1 * *")
        for job in (jobs["secrets"], history["jobs"]["history"]):
            self.assertEqual(job["steps"][0]["with"]["fetch-depth"], 0)
            artifact = job["steps"][-1]
            self.assertEqual(artifact["if"], "always()")
            self.assertEqual(artifact["with"]["retention-days"], 7)


if __name__ == "__main__":
    unittest.main()
