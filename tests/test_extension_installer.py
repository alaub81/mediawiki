"""Exercise the real source installer against local Git branches, tags and commits."""

from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "resources/mediawiki/install-extensions.sh"


class ExtensionInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.repository = self.directory / "upstream"
        self.git("init", "-q", "--initial-branch=main", str(self.repository))
        self.git("config", "user.name", "Extension test")
        self.git("config", "user.email", "test@example.invalid")
        self.marker = self.repository / "marker"
        self.marker.write_text("release")
        self.git("add", "marker")
        self.git("commit", "-qm", "release")
        self.release = self.git("rev-parse", "HEAD")
        self.git("tag", "1.2.3")
        self.git("switch", "-qc", "REL1_46")
        self.marker.write_text("release branch")
        self.git("commit", "-qam", "branch update")
        self.branch = self.git("rev-parse", "HEAD")
        self.manifest = self.directory / "sources"
        self.destination = self.directory / "extensions"
        self.receipt = self.directory / "receipt"

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args],
            cwd=self.repository if self.repository.exists() else self.directory,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()

    def install(self, rows, names):
        self.manifest.write_text(
            "\n".join(f"{name} {self.repository} {source}" for name, source in rows) + "\n"
        )
        return subprocess.run(
            [
                "sh",
                str(INSTALLER),
                str(self.manifest),
                str(self.destination),
                str(self.receipt),
                *names,
            ],
            text=True,
            capture_output=True,
            check=False,
        )

    def test_installs_exact_branch_tag_and_commit_and_records_the_resolved_sources(self):
        result = self.install(
            [
                ("Branch", "branch REL1_46"),
                ("Release", "tag 1.2.3"),
                ("Pinned", f"commit main {self.release}"),
            ],
            ["Branch", "Release", "Pinned"],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.destination / "Branch/marker").read_text(), "release branch")
        for name in ("Release", "Pinned"):
            self.assertEqual((self.destination / name / "marker").read_text(), "release")
        self.assertEqual(
            dict(line.split() for line in self.receipt.read_text().splitlines()),
            {"Branch": self.branch, "Release": self.release, "Pinned": self.release},
        )

    def test_missing_release_branch_or_tag_never_falls_back_to_main(self):
        for source in ("branch REL1_99", "tag REL1_46"):
            with self.subTest(source=source):
                result = self.install([("Absent", source)], ["Absent"])
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.destination / "Absent/marker").exists())
                self.assertEqual(self.receipt.read_text(), "")

    def test_missing_duplicate_unknown_or_invalid_sources_fail(self):
        for rows, names in (
            ([("Other", "branch REL1_46")], ["Missing"]),
            ([("Duplicate", "branch main"), ("Duplicate", "tag 1.2.3")], ["Duplicate"]),
            ([("Unknown", "fallback main")], ["Unknown"]),
            ([("Invalid", "commit main deadbeef")], ["Invalid"]),
        ):
            with self.subTest(rows=rows):
                result = self.install(rows, names)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.receipt.read_text(), "")
